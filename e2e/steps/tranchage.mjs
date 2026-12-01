// Étapes du tranchage : le service (faux moteur) tranche en tâche de fond, le gérant relit le résultat.
import { Then } from '@cucumber/cucumber';
import { expect } from '@playwright/test';

const latest = (page) => page.locator('#admin-orders .admin-order').first();

Then('la commande la plus récente a un prix ferme issu du tranchage', async function () {
  // Le tranchage tourne en tâche de fond : on relit l'onglet jusqu'au résultat.
  await expect.poll(async () => {
    await this.page.locator('.admin-tabs [data-tab="orders"]').click();
    return latest(this.page).locator('.firm-price').count();
  }, { timeout: 30_000, message: 'le prix ferme devait apparaître' }).toBe(1);
  await expect(latest(this.page).locator('.firm-price')).toContainText('Prix ferme');
});

Then('la commande la plus récente est marquée « prix à confirmer »', async function () {
  await expect(latest(this.page).locator('.price-to-confirm')).toBeVisible();
});

Then('le G-code de la commande la plus récente est téléchargeable', async function () {
  const href = await latest(this.page).locator('a.gcode').getAttribute('href');
  const response = await this.context.request.get(`${this.baseUrl}/${href}`);
  expect(response.status()).toBe(200);
  expect(await response.text()).toContain('estimated printing time');
});
