// Mesure, dans le vrai configurateur (site local, Edge sans fenêtre), le temps et le plus long blocage du
// fil principal pour chaque pièce : chargement, orientation automatique, comparaison d'orientations,
// supports retirés puis remis, parois fines. Usage : node mesurer-site.mjs <dossier> <fichier>...
import { chromium } from 'playwright-core';
import path from 'node:path';

const [DIR, ...NOMS] = process.argv.slice(2);
const URL = 'http://127.0.0.1:8000/';
const browser = await chromium.launch({ channel: 'msedge' });
const resultats = [];

for (const nom of NOMS) {
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  await page.addInitScript(() => {
    window.__taches = [];
    new PerformanceObserver((l) => window.__taches.push(...l.getEntries().map((e) => [e.startTime, e.duration]))).observe({ type: 'longtask' });
  });
  await page.goto(URL);
  await page.waitForSelector('#file-input', { state: 'attached' });
  const ligne = { fichier: nom };

  async function mesure(etape, action, fini) {
    const t0 = await page.evaluate(() => performance.now());
    const debut = Date.now();
    await action();
    await page.waitForFunction(fini, null, { timeout: 300_000, polling: 100 });
    const duree = Date.now() - debut;
    await page.waitForTimeout(400);
    const t = await page.evaluate((t0) => window.__taches.filter(([s]) => s >= t0).map(([, d]) => d), t0);
    ligne[etape] = `${(duree / 1000).toFixed(1)} s, blocage max ${(Math.max(0, ...t) / 1000).toFixed(1)} s`;
  }

  await mesure('chargement',
    () => page.setInputFiles('#file-input', path.join(DIR, nom)),
    () => document.querySelector('#file-name')?.textContent?.trim() && !document.querySelector('#loading')
      && document.querySelector('#est-total')?.textContent?.trim() !== '—');
  ligne.dimensions = (await page.textContent('#dims'))?.trim();
  ligne.prix = (await page.textContent('#est-total'))?.trim();
  ligne.avertissements = (await page.$$eval('#mesh-warnings li', (l) => l.map((e) => e.textContent.trim()))).join(' | ') || 'aucun';

  await mesure('orientation auto', () => page.click('#auto-orient'), () => true);
  await mesure('comparer', () => page.click('#compare-orient'), () => !document.querySelector('#compare-orient')?.disabled);
  await mesure('supports off/on', async () => { await page.click('#supports-on'); await page.click('#supports-on'); }, () => true);
  await mesure('parois fines', () => page.click('#check-walls'),
    () => /paroi|échantillon/i.test(document.querySelector('#walls-info')?.textContent ?? ''));
  ligne.parois = (await page.textContent('#walls-info'))?.trim().replace(/\s+/g, ' ');
  resultats.push(ligne);
  console.log(JSON.stringify(ligne));
  await page.close();
}
await browser.close();
