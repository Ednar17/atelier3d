// Étapes de la vente : livraison, TVA, paiement (prestataire simulé par le serveur de test).
import { Then, When } from '@cucumber/cucumber';
import { expect } from '@playwright/test';

const drawer = (page) => page.locator('.cart-drawer.open');

When('je choisis la livraison par envoi', async function () {
  await drawer(this.page).locator('#delivery input[value="shipping"]').check();
});

When('je choisis le retrait à l\'atelier', async function () {
  await drawer(this.page).locator('#delivery input[value="pickup"]').check();
});

Then('le panier facture un envoi de {string}', async function (price) {
  await expect(drawer(this.page).locator('.cart-shipping')).toContainText(price.replace(' €', ' €'));
});

Then('le panier ne facture aucun envoi', async function () {
  await expect(drawer(this.page).locator('.cart-items-total')).toBeVisible();
  await expect(drawer(this.page).locator('.cart-shipping')).toHaveCount(0);
});

When('je saisis l\'adresse de livraison {string}, {string}, {string}', async function (line1, postcode, city) {
  const panel = drawer(this.page);
  await panel.locator('.ship-name').fill('Camille Martin');
  await panel.locator('.ship-line1').fill(line1);
  await panel.locator('.ship-postcode').fill(postcode);
  await panel.locator('.ship-city').fill(city);
});

Then('la commande la plus récente est à envoyer au {string}', async function (line1) {
  const info = this.page.locator('#admin-orders .admin-order').first().locator('.delivery-info');
  await expect(info).toContainText('Envoi');
  await expect(info).toContainText(line1);
});

When('je règle la TVA à {int} %', async function (rate) {
  await this.page.locator('.admin-tabs [data-tab="shop"]').click();
  await this.page.locator('#s-vat-mode').selectOption('rate');
  const input = this.page.locator('#s-vat-rate');
  await input.fill(String(rate));
  await input.blur();
  await this.page.locator('#save-shop').click();
});

Then('le panier indique une TVA de {int} % comprise dans le total', async function (rate) {
  await expect(drawer(this.page).locator('.cart-vat')).toContainText(`TVA ${rate} %`);
});

When('je paie en ligne', async function () {
  await drawer(this.page).locator('.pay').click();
  await expect(this.page).toHaveURL(/\/suivi\/[A-Za-z0-9_-]+\?paiement=ok$/);
});

When('j\'ouvre la facture depuis la page de suivi', async function () {
  await this.page.locator('#invoice-link').click();
});

Then('la facture porte un numéro de facture', async function () {
  await expect(this.page.locator('#invoice-number')).toHaveText(/^F\d{4}-\d{6}$/);
});

Then('la facture indique que la TVA n\'est pas applicable', async function () {
  await expect(this.page.locator('#vat-mention')).toHaveText('TVA non applicable, art. 293 B du CGI');
});
