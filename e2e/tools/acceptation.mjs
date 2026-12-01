// Joue les scénarios Gherkin sur un profil d'appareil :  node e2e/tools/acceptation.mjs iphone
// Profils : desktop, mobile, pixel (Android, Chrome), iphone (iOS, moteur de Safari).
import { spawnSync } from 'node:child_process';
import { ROOT } from '../support/python.mjs';

const profile = process.argv[2] ?? 'desktop';
// En CI, les scénarios marqués @instable-iphone sont sautés sur iPhone (voir docs/PASSATION.md) ;
// en local, ils sont toujours joués pour pouvoir les corriger.
const args = profile === 'iphone' && process.env.CI ? ['cucumber-js', '--tags', process.platform === 'win32' ? '"not @instable-iphone"' : 'not @instable-iphone'] : ['cucumber-js'];
const result = spawnSync('npx', args, {
  cwd: ROOT, stdio: 'inherit', shell: process.platform === 'win32', env: { ...process.env, E2E_PROFILE: profile },
});
process.exit(result.status ?? 1);
