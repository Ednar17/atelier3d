// Rejoue les tests système et d'acceptation contre le site tel qu'il sera déployé :
// image Linux construite par le Dockerfile + PostgreSQL, lancés par docker compose.
//   npm run test:docker
// La pile de test est isolée (projet compose à part, mot de passe jetable) et détruite à la fin.
import { spawnSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { adminPasswordHash } from '../support/fixtures.mjs';
import { ROOT } from '../support/python.mjs';

const PROJECT = 'atelier3d-test';
const env = { ...process.env, POSTGRES_PASSWORD: randomBytes(24).toString('hex'), E2E_COMPOSE_PROJECT: PROJECT, ADMIN_PASSWORD_HASH: adminPasswordHash() };
const compose = ['compose', '-p', PROJECT, '-f', 'docker-compose.yml', '-f', 'docker-compose.test.yml'];

const run = (cmd, args, extra = {}) =>
  spawnSync(cmd, args, { cwd: ROOT, env: { ...env, ...extra }, stdio: 'inherit', shell: process.platform === 'win32' }).status ?? 1;

let failed = 0;
try {
  if (run('docker', [...compose, 'up', '--build', '--detach', '--wait']) !== 0) throw new Error('Démarrage de la pile Docker impossible.');
  const suites = [
    ['système', ['playwright', 'test']],
    ['acceptation ordinateur', ['cucumber-js']],
    ['acceptation mobile', ['cucumber-js'], { E2E_PROFILE: 'mobile' }],
  ];
  for (const [name, args, extra] of suites) {
    console.log(`\n=== Docker : ${name} ===`);
    if (run('npx', args, extra) !== 0) failed += 1;
  }
} catch (e) {
  console.error(e.message);
  failed += 1;
} finally {
  if (failed) run('docker', [...compose, 'logs', '--tail', '40', 'web']);
  run('docker', [...compose, 'down', '--volumes']);
}
process.exit(failed ? 1 : 0);
