// Lance le site en local :  npm start   (PORT=8000 par défaut)
// Utilise DATABASE_URL si elle est définie, sinon une base SQLite locale.
import { spawn } from 'node:child_process';
import path from 'node:path';
import { ROOT, pythonPath } from './python.mjs';

const port = process.env.PORT ?? '8000';
const child = spawn(
  pythonPath(),
  ['-m', 'uvicorn', 'app.main:create_app', '--factory', '--app-dir', path.join(ROOT, 'backend'), '--port', port],
  { cwd: ROOT, stdio: 'inherit' },
);
child.on('exit', (code) => process.exit(code ?? 0));
for (const signal of ['SIGINT', 'SIGTERM']) process.on(signal, () => child.kill());
