// Trouve l'interpréteur Python du projet : variable PYTHON, sinon l'environnement
// virtuel backend/.venv, sinon le python du système.
// Utilisable en ligne de commande :  node e2e/support/python.mjs -m pytest backend
import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');

export function pythonPath() {
  const candidates = [
    process.env.PYTHON,
    path.join(ROOT, 'backend', '.venv', 'Scripts', 'python.exe'),
    path.join(ROOT, 'backend', '.venv', 'bin', 'python'),
  ];
  return candidates.find((p) => p && existsSync(p)) ?? 'python';
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const result = spawnSync(pythonPath(), process.argv.slice(2), { stdio: 'inherit', cwd: ROOT });
  process.exit(result.status ?? 1);
}
