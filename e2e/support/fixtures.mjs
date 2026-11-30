// Fichiers d'essai : les STL sont fabriqués à la volée, le STEP est un cube de 10 mm versionné.
import { randomBytes, scryptSync } from 'node:crypto';
import { devices } from '@playwright/test';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { ROOT } from './python.mjs';

/** Cube plein de `size` mm encodé en STL binaire (12 triangles, normales vers l'extérieur). */
export function stlCube(size) {
  const [a, b] = [-size / 2, size / 2];
  const quads = [
    [[a, a, 0], [a, b, 0], [b, b, 0], [b, a, 0]],
    [[a, a, size], [b, a, size], [b, b, size], [a, b, size]],
    [[a, a, 0], [b, a, 0], [b, a, size], [a, a, size]],
    [[a, b, 0], [a, b, size], [b, b, size], [b, b, 0]],
    [[a, a, 0], [a, a, size], [a, b, size], [a, b, 0]],
    [[b, a, 0], [b, b, 0], [b, b, size], [b, a, size]],
  ];
  const tris = quads.flatMap(([p, q, r, s]) => [[p, q, r], [p, r, s]]);
  const buf = Buffer.alloc(84 + tris.length * 50);
  buf.writeUInt32LE(tris.length, 80);
  tris.forEach((tri, t) => tri.flat().forEach((v, k) => buf.writeFloatLE(v, 84 + t * 50 + 12 + k * 4)));
  return buf;
}

export const stlFile = (size, name = `cube-${size}mm.stl`) => ({ name, mimeType: 'model/stl', buffer: stlCube(size) });

/** Le même cube au format OBJ (texte), faces à quatre côtés. */
export function objFile(size) {
  const [a, b] = [-size / 2, size / 2];
  const v = [[a, a, 0], [b, a, 0], [b, b, 0], [a, b, 0], [a, a, size], [b, a, size], [b, b, size], [a, b, size]];
  const f = [[1, 4, 3, 2], [5, 6, 7, 8], [1, 2, 6, 5], [2, 3, 7, 6], [3, 4, 8, 7], [4, 1, 5, 8]];
  const text = [...v.map((p) => 'v ' + p.join(' ')), ...f.map((q) => 'f ' + q.join(' '))].join('\n');
  return { name: `cube-${size}mm.obj`, mimeType: 'model/obj', buffer: Buffer.from(text) };
}

/** Cube de 20 mm auquel il manque un triangle : un maillage ouvert. */
export function holedStlFile() {
  const buffer = Buffer.from(stlCube(20).subarray(0, 84 + 11 * 50));
  buffer.writeUInt32LE(11, 80);
  return { name: 'cube-troue.stl', mimeType: 'model/stl', buffer };
}

// Cube de 10 mm au format STEP, fabriqué par e2e/tools/make-example.mjs et versionné ici :
// les tests ne dépendent d'aucun fichier caché dans node_modules.
export const stepFile = () => ({
  name: 'cube-10mm.stp',
  mimeType: 'model/step',
  buffer: readFileSync(path.join(ROOT, 'e2e', 'support', 'cube-10mm.step')),
});

export const brokenFile = (name) => ({ name, mimeType: 'application/octet-stream', buffer: Buffer.from('ceci n’est pas un modèle 3D') });

/** « 8,95 € » → 895 (centimes). */
export function parseEuro(text) {
  const m = text.replace(/[\s  ]/g, '').match(/^(\d+),(\d{2})€$/);
  if (!m) throw new Error(`Montant illisible : « ${text} »`);
  return Number(m[1]) * 100 + Number(m[2]);
}

export const PROFILES = {
  desktop: { viewport: { width: 1366, height: 820 } },
  mobile: { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 },
  // Appareils réels décrits par Playwright : taille d'écran, densité, tactile, identité du navigateur.
  pixel: devices['Pixel 7'],       // Android, moteur de Chrome
  iphone: devices['iPhone 14'],    // iOS, moteur de Safari (WebKit)
};

/** Moteur de navigateur à lancer pour un profil : WebKit pour l'iPhone, Chromium sinon. */
export const engineOf = (profile) => (PROFILES[profile]?.defaultBrowserType === 'webkit' ? 'webkit' : 'chromium');

/**
 * Navigateur utilisé : Edge (présent sur Windows) par défaut ; PW_CHANNEL=chrome pour Chrome ;
 * PW_CHANNEL=chromium (ou vide) pour le Chromium fourni avec Playwright, comme en intégration continue.
 */
export const CHANNEL = ['', 'chromium'].includes(process.env.PW_CHANNEL ?? 'msedge') ? '' : (process.env.PW_CHANNEL ?? 'msedge');

/** Adresse saisie par le client fictif des tests au moment de commander. */
export const CLIENT_EMAIL = 'camille.martin@exemple.fr';

// Mot de passe administrateur des tests : une valeur d'essai, propre au banc de test.
export const ADMIN_PASSWORD = 'mot-de-passe-des-tests-e2e';

/** Empreinte au format attendu par le serveur (voir backend/app/admin_auth.py). */
export function adminPasswordHash(password = ADMIN_PASSWORD) {
  const salt = randomBytes(16);
  return `scrypt:${salt.toString('hex')}:${scryptSync(password, salt, 32, { N: 2 ** 14, r: 8, p: 1 }).toString('hex')}`;
}
