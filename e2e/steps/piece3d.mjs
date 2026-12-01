// Étapes de l'examen de la pièce en 3D : surplombs, dépassement, orientations, coupe, parois, mesure.
import { Then, When } from '@cucumber/cucumber';
import { expect } from '@playwright/test';

Then('la légende de la pièce signale {string}', async function (label) {
  await expect(this.page.locator('#legend')).toContainText(label);
});

Then('la légende de la pièce ne signale pas {string}', async function (label) {
  await expect(this.page.locator('#legend')).not.toContainText(label);
});

When('je compare des orientations', async function () {
  await this.page.locator('#compare-orient').click();
});

Then('l\'orientation {string} est proposée avec un prix et une durée', async function (label) {
  const offer = this.page.locator('#offers li', { hasText: label });
  await expect(offer.locator('.offer-price')).toContainText('€');
  await expect(offer.locator('.offer-price')).toContainText(/\d+ ?(min|h)/);
});

When('je choisis l\'orientation {string}', async function (label) {
  await this.page.locator('#offers li', { hasText: label }).getByRole('button', { name: 'Choisir' }).click();
});

When('je coupe la pièce à mi-hauteur', async function () {
  const slider = this.page.locator('#layer-cut');
  const max = Number(await slider.getAttribute('max'));
  await slider.fill(String(Math.round(max / 2)));
});

Then('la hauteur de coupe affichée est en millimètres', async function () {
  await expect(this.page.locator('#layer-val')).toHaveText(/^\d+,\d mm$/);
});

When('je repère les parois fines', async function () {
  await this.page.locator('#check-walls').click();
});

Then('les parois fines sont signalées en violet', async function () {
  await expect(this.page.locator('#walls-info')).toContainText('en violet');
});

When('je mesure entre deux points de la pièce', async function () {
  await this.page.locator('#measure').click();
  const canvas = this.page.locator('#viewer canvas');
  await canvas.scrollIntoViewIfNeeded();
  const box = await canvas.boundingBox();
  // Le centre de la vue tombe sur la pièce (la caméra la cadre au chargement) ; le second point,
  // un peu plus bas, aussi.
  await canvas.click({ position: { x: box.width / 2, y: box.height / 2 } });
  await canvas.click({ position: { x: box.width / 2, y: box.height / 2 + Math.min(30, box.height / 8) } });
});

Then('une distance en millimètres est affichée', async function () {
  await expect(this.page.locator('#measure-value')).toHaveText(/^\d+,\d mm$/);
});
