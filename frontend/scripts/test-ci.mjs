// Lance les tests unitaires Angular une seule fois, sans fenêtre (voir karma.conf.cjs).
// Navigateur : Edge par défaut ; PW_CHANNEL=chrome pour utiliser Chrome.
import { spawnSync } from 'node:child_process';

const result = spawnSync('npx', ['ng', 'test', '--watch=false', '--browsers=Playwright', '--code-coverage'], {
  stdio: 'inherit',
  shell: true,
  env: { ...process.env, NG_CLI_ANALYTICS: 'false' },
});
process.exit(result.status ?? 1);
