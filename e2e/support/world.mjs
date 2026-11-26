// Contexte partagé par les étapes Gherkin : un serveur et un navigateur pour toute la
// campagne, une page neuve (panier vide) par scénario.
import { After, AfterAll, Before, BeforeAll, Status, World, setDefaultTimeout, setWorldConstructor } from '@cucumber/cucumber';
import { chromium } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import path from 'node:path';
import { CHANNEL, PROFILES } from './fixtures.mjs';
import { ROOT } from './python.mjs';
import { startServer } from './server.mjs';

setDefaultTimeout(30_000);

let server, browser;

BeforeAll({ timeout: 60_000 }, async () => {
  server = await startServer(Number(process.env.E2E_PORT ?? 8102));
  browser = await chromium.launch(CHANNEL ? { channel: CHANNEL } : {});
});

AfterAll(async () => {
  await browser?.close();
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
  this.context = await browser.newContext({ ...PROFILES[this.profile], locale: 'fr-FR', serviceWorkers: 'block' });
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
