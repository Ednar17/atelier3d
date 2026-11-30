// Étapes du suivi de commande : le gérant fait avancer la commande, le client la suit par son lien.
import { Then, When } from '@cucumber/cucumber';
import { expect } from '@playwright/test';
import { CLIENT_EMAIL } from '../support/fixtures.mjs';

const latest = (page) => page.locator('#admin-orders .admin-order').first();

When('je suis le lien de suivi de ma commande', async function () {
  await this.page.locator('.cart-drawer.open .tracking-link').click();
  await expect(this.page).toHaveURL(/\/suivi\/[A-Za-z0-9_-]{32,}$/);
  this.trackingUrl = this.page.url();
});

When('je rouvre ma page de suivi', async function () {
  await this.page.goto(this.trackingUrl);
});

When('j\'ouvre la page de suivi {string}', async function (token) {
  await this.page.goto(`${this.baseUrl}/suivi/${token}`);
});

Then('la page de suivi indique l\'état {string}', async function (label) {
  await expect(this.page.locator('#tracking-status')).toHaveText(label);
});

Then('la page de suivi indique le numéro de suivi {string}', async function (number) {
  await expect(this.page.locator('#tracking-number')).toHaveText(number);
});

Then('la page de suivi ne montre pas l\'adresse e-mail du client', async function () {
  await expect(this.page.locator('main')).not.toContainText(CLIENT_EMAIL);
});

Then('la page de suivi indique que le lien n\'est pas valable', async function () {
  await expect(this.page.locator('#tracking-missing')).toContainText('pas valable');
});

When('je fais passer la commande la plus récente à {string}', async function (label) {
  await latest(this.page).locator('.advance', { hasText: label }).click();
  await expect(latest(this.page).locator('.order-status')).toHaveText(label);
});

When('j\'expédie la commande la plus récente avec le numéro de suivi {string}', async function (number) {
  await latest(this.page).locator('.tracking-number').fill(number);
  await latest(this.page).locator('.advance', { hasText: 'Expédiée' }).click();
  await expect(latest(this.page).locator('.order-status')).toHaveText('Expédiée');
});
