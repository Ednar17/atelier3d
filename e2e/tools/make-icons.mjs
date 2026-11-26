// Fabrique les icônes PNG de l'application mobile à partir de frontend/public/icon-maskable.svg.
//   node e2e/tools/make-icons.mjs
import { chromium } from '@playwright/test';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { CHANNEL } from '../support/fixtures.mjs';
import { ROOT } from '../support/python.mjs';

const pub = path.join(ROOT, 'frontend', 'public');
const svg = readFileSync(path.join(pub, 'icon-maskable.svg'), 'utf8');
const browser = await chromium.launch(CHANNEL ? { channel: CHANNEL } : {});
for (const size of [192, 512]) {
  const page = await browser.newPage({ viewport: { width: size, height: size } });
  await page.setContent(`<body style="margin:0">${svg.replace('<svg ', `<svg width="${size}" height="${size}" `)}</body>`);
  await page.screenshot({ path: path.join(pub, 'icons', `icon-${size}x${size}.png`) });
  await page.close();
}
await browser.close();
console.log('Icônes générées dans frontend/public/icons');
