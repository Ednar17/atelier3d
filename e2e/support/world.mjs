// Contexte partagé par les étapes Gherkin : un serveur et un navigateur pour toute la
// campagne, une page neuve (panier vide) par scénario.
import { After, AfterAll, Before, BeforeAll, Status, World, setDefaultTimeout, setWorldConstructor } from '@cucumber/cucumber';
import { chromium, webkit } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import path from 'node:path';
import { CHANNEL, PROFILES, engineOf } from './fixtures.mjs';
import { ROOT } from './python.mjs';
import { startServer } from './server.mjs';

setDefaultTimeout(30_000);

let server, browser;

BeforeAll({ timeout: 60_000 }, async () => {
  server = await startServer(Number(process.env.E2E_PORT ?? 8102));
  // E2E_PROFILE=iphone : moteur de Safari (WebKit) ; sinon Chromium (Edge, Chrome ou celui de Playwright).
  const profile = process.env.E2E_PROFILE ?? 'desktop';
  browser = engineOf(profile) === 'webkit' ? await webkit.launch() : await chromium.launch(CHANNEL ? { channel: CHANNEL } : {});
});

AfterAll({ timeout: 60_000 }, async () => {
  // La fermeture de WebKit sous Linux peut traîner : on ne l'attend pas plus de 15 s, les tests
  // sont déjà terminés et le processus s'arrête de toute façon juste après.
  await Promise.race([browser?.close(), new Promise((resolve) => setTimeout(resolve, 15_000))]);
  await server?.stop();
});

class AtelierWorld extends World {
  get server() { return server; }
  get baseUrl() { return server.url; }
  get profile() { return this.parameters.profile ?? process.env.E2E_PROFILE ?? 'desktop'; }
  /** Erreurs JavaScript et violations de la politique de sécurité vues pendant le scénario. */
  problems = [];
}
setWorldConstructor(AtelierWorld);

Before(async function () {
  const { defaultBrowserType, ...device } = PROFILES[this.profile];
  this.context = await browser.newContext({ ...device, locale: 'fr-FR', serviceWorkers: 'block' });
  this.page = await this.context.newPage();
  this.page.on('pageerror', (e) => this.problems.push(`exception : ${e.message}`));
  this.page.on('console', (m) => m.type() === 'error' && this.problems.push(`console : ${m.text()}`));
});

After(async function ({ result, pickle }) {
  if (result?.status === Status.FAILED) {
    const dir = path.join(ROOT, 'reports', 'captures');
    mkdirSync(dir, { recursive: true });
    const file = path.join(dir, pickle.name.replace(/[^\p{L}\p{N}]+/gu, '-').slice(0, 80) + `-${this.profile}.png`);
    await this.page.screenshot({ path: file, fullPage: true }).catch(() => {});
    this.attach(`Capture : ${file}`);
  }
  await this.context.close();
});
