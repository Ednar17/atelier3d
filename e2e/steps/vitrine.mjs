// Étapes de la vitrine : réalisations, délai, fiches matières, pages légales.
import { Then, When } from '@cucumber/cucumber';
import { expect } from '@playwright/test';

// Plus petite image PNG valable (1 × 1 pixel) : le serveur reconnaît le format à son contenu.
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64');

When('j\'ajoute la réalisation {string} avec sa photo', async function (alt) {
  await this.page.locator('.admin-tabs [data-tab="vitrine"]').click();
  await this.page.setInputFiles('#photo-file', { name: 'vase.png', mimeType: 'image/png', buffer: PNG });
  await this.page.locator('#photo-alt').fill(alt);
  await this.page.locator('#add-photo').click();
});

Then('la rubrique des réalisations montre {string}', async function (alt) {
  await expect(this.page.locator(`#realisations img[alt="${alt}"]`)).toHaveCount(1);
});

Then('la rubrique des réalisations n\'est pas affichée', async function () {
  await expect(this.page.locator('#material option')).not.toHaveCount(0);
  await expect(this.page.locator('#realisations')).toHaveCount(0);
});

Then('le devis indique un délai estimé en jours ouvrés', async function () {
  await expect(this.page.locator('#est-lead')).toHaveText(/^\d+ jours ouvrés$/);
});

Then('la fiche de la matière indique {string}', async function (text) {
  await expect(this.page.locator('#material-advice')).toContainText(text);
});

When('j\'ouvre la page {string} depuis le pied de page', async function (label) {
  await this.page.goto(this.baseUrl + '/');
  await this.page.locator('.site-footer').getByRole('link', { name: label, exact: true }).click();
});

Then('la page indique qu\'elle est à compléter par l\'atelier', async function () {
  await expect(this.page.locator('#legal-todo')).toContainText('à compléter');
});
