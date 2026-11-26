// Tests système : l'application complète (navigateur + FastAPI + base) vue comme une boîte noire.
import { defineConfig } from '@playwright/test';
import { CHANNEL, PROFILES } from './e2e/support/fixtures.mjs';

const channel = CHANNEL ? { channel: CHANNEL } : {};

export default defineConfig({
  testDir: 'e2e/system',
  globalSetup: './e2e/system/global-setup.mjs',
  timeout: 45_000,
  // Un seul exécutant : les tests comptent les commandes en base, que deux exécutants
  // en parallèle (ordinateur et mobile) fausseraient l'un pour l'autre.
  workers: 1,
  reporter: [['list'], ['html', { outputFolder: 'reports/systeme', open: 'never' }]],
  use: { baseURL: 'http://127.0.0.1:8101', locale: 'fr-FR', trace: 'retain-on-failure' },
  projects: [
    { name: 'ordinateur', use: { ...PROFILES.desktop, ...channel } },
    { name: 'mobile', use: { ...PROFILES.mobile, ...channel } },
    // Appareils précis. L'iPhone tourne sur WebKit, le moteur de Safari : pas de « channel ».
    { name: 'pixel', use: { ...PROFILES.pixel, ...channel } },
    { name: 'iphone', use: { ...PROFILES.iphone } },
  ],
});
