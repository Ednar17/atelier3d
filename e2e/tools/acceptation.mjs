// Joue les scénarios Gherkin sur un profil d'appareil :  node e2e/tools/acceptation.mjs iphone
// Profils : desktop, mobile, pixel (Android, Chrome), iphone (iOS, moteur de Safari).
import { spawnSync } from 'node:child_process';
import { ROOT } from '../support/python.mjs';

const profile = process.argv[2] ?? 'desktop';
const result = spawnSync('npx', ['cucumber-js'], {
  cwd: ROOT, stdio: 'inherit', shell: process.platform === 'win32', env: { ...process.env, E2E_PROFILE: profile },
});
process.exit(result.status ?? 1);
