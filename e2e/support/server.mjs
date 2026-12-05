// Démarre l'application complète (FastAPI + front Angular compilé) pour les tests de bout en bout,
// avec une base de données neuve et jetable à chaque lancement.
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { adminPasswordHash } from './fixtures.mjs';
import { ROOT, pythonPath } from './python.mjs';

const DIST = path.join(ROOT, 'frontend', 'dist', 'frontend', 'browser');

// E2E_COMPOSE_PROJECT : les tests visent le site déjà lancé par docker compose (image Linux +
// PostgreSQL) au lieu de démarrer un serveur local. Voir e2e/tools/test-docker.mjs.
const COMPOSE = process.env.E2E_COMPOSE_PROJECT;

/**
 * Nombre de commandes réellement enregistrées en base (lu directement, sans passer par l'API).
 * dbUrl : adresse SQLAlchemy de la base du serveur de test (SQLite jetable, ou PostgreSQL en CI).
 */
export function countOrders(dbUrl) {
  const sql = 'select count(*) from orders';
  const code = `import sys,sqlalchemy as s;e=s.create_engine(sys.argv[1]);c=e.connect();print(c.execute(s.text('${sql}')).scalar());c.close();e.dispose()`;
  const result = COMPOSE
    ? spawnSync('docker', ['compose', '-p', COMPOSE, 'exec', '-T', 'db', 'psql', '-U', 'atelier3d', '-d', 'atelier3d', '-tAc', sql], { encoding: 'utf8' })
    : spawnSync(pythonPath(), ['-c', code, dbUrl], { encoding: 'utf8' });
  const n = Number.parseInt(result.stdout, 10);
  if (Number.isNaN(n)) throw new Error(`Lecture de la base impossible : ${result.stderr || result.error}`);
  return n;
}

async function waitReady(url, alive = () => true) {
  const deadline = Date.now() + 30_000;
  for (;;) {
    if (!alive()) throw new Error("Le serveur s'est arrêté au démarrage.");
    try {
      if ((await fetch(`${url}/healthz`)).ok) return;
    } catch { /* pas encore prêt */ }
    if (Date.now() > deadline) throw new Error('Le serveur ne répond pas après 30 s.');
    await new Promise((r) => setTimeout(r, 200));
  }
}

export async function startServer(port, { quiet = true } = {}) {
  const url = `http://127.0.0.1:${port}`;

  if (COMPOSE) {
    await waitReady(url);
    return { url, dbUrl: '', countOrders: () => countOrders(), stop: async () => {} };
  }

  if (!existsSync(path.join(DIST, 'index.html')))
    throw new Error('Front non compilé : lancez « npm run build » avant les tests de bout en bout.');

  const dir = mkdtempSync(path.join(os.tmpdir(), 'atelier3d-'));
  // Service de tranchage réel (slicer/service.py) piloté par un faux PrusaSlicer : tout le chemin
  // HTTP est exercé ; seul le moteur est simulé (le vrai ne tourne que dans son image Docker).
  const slicerPort = port + 1000;
  const slicer = spawn(pythonPath(), [path.join(ROOT, 'slicer', 'service.py')], {
    cwd: ROOT,
    stdio: quiet ? 'ignore' : 'inherit',
    env: {
      ...process.env,
      PORT: String(slicerPort),
      SLICER_BIN: `"${pythonPath()}" "${path.join(ROOT, 'slicer', 'tests', 'faux_trancheur.py')}"`,
      FAUX_TRANCHEUR_SECONDES: '36000',          // 10 h : bien plus que l'estimation, l'écart doit être signalé
    },
  });
  // E2E_DATABASE_URL permet de rejouer les tests sur un vrai PostgreSQL (c'est le cas en CI).
  const dbUrl = process.env.E2E_DATABASE_URL ?? `sqlite:///${path.join(dir, 'test.db').replaceAll('\\', '/')}`;
  const child = spawn(
    pythonPath(),
    ['-m', 'uvicorn', 'app.main:create_app', '--factory', '--app-dir', path.join(ROOT, 'backend'), '--port', String(port), '--log-level', 'warning',
     '--no-proxy-headers'],   // X-Forwarded-For jamais cru par uvicorn (backend/tests/unit/test_lancement.py)
    {
      cwd: ROOT,
      stdio: quiet ? 'ignore' : 'inherit',
      env: {
        ...process.env,
        DATABASE_URL: dbUrl,
        // Les tests enchaînent les requêtes depuis une seule adresse : limites relevées.
        RATE_LIMIT_PER_MINUTE: '100000',
        ORDER_LIMIT_PER_MINUTE: '1000',
        ADMIN_LOGIN_LIMIT_PER_MINUTE: '1000',
        UPLOAD_LIMIT_PER_MINUTE: '1000',
        // Paiement par le prestataire simulé du serveur : aucun appel extérieur pendant les tests.
        PAYMENT_PROVIDER: 'simulation',
        TRACK_LIMIT_PER_MINUTE: '100000',
        UPLOAD_DIR: path.join(dir, 'fichiers'),
        SLICER_URL: `http://127.0.0.1:${slicerPort}`,
        ADMIN_PASSWORD_HASH: adminPasswordHash(),
      },
    },
  );

  try {
    await waitReady(url, () => child.exitCode === null);
  } catch (e) {
    child.kill();
    slicer.kill();
    throw e;
  }

  return {
    url,
    dbUrl,
    countOrders: () => countOrders(dbUrl),
    async stop() {
      slicer.kill();
      child.kill();
      await new Promise((r) => (child.exitCode !== null ? r() : child.once('exit', r)));
      rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
    },
  };
}
