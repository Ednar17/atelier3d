// Étapes des scénarios Gherkin. Chaque phrase pilote le site comme le ferait un client.
import { Given, Then, When } from '@cucumber/cucumber';
import { expect } from '@playwright/test';
import { CLIENT_EMAIL, brokenFile, holedStlFile, objFile, parseEuro, stepFile, stlFile } from '../support/fixtures.mjs';

const CART_KEY = 'atelier3d.cart.v2';

// ── Outils ─────────────────────────────────────────────────────────────────
const total = (page) => page.locator('#est-total');

async function totalCents(page) {
  await expect(total(page)).toContainText('€');
  return parseEuro(await total(page).innerText());
}

/** Mémorise le prix affiché juste avant une action, pour pouvoir dire ensuite s'il a monté ou baissé. */
async function remember(world) {
  const text = await total(world.page).innerText();
  world.previousTotal = text.includes('€') ? parseEuro(text) : null;
}

async function waitForNewTotal(world) {
  await expect.poll(async () => {
    const text = await total(world.page).innerText();
    return text.includes('€') ? parseEuro(text) : null;
  }, { message: 'le prix devait changer' }).not.toBe(world.previousTotal);
  return totalCents(world.page);
}

async function closeCart(page) {
  if (await page.locator('.cart-drawer.open').count()) {
    await page.keyboard.press('Escape');
    await expect(page.locator('.cart-drawer.open')).toHaveCount(0);
  }
}

async function loadDemo(world) {
  await world.page.locator('#demo-btn').click();
  await expect(world.page.locator('#dims')).toHaveText('60,0 × 24,0 × 50,0 mm');
  await totalCents(world.page);
}

const drawer = (page) => page.locator('.cart-drawer.open');
const cartTotal = (page) => drawer(page).locator('.cart-total');

// ── Navigation ─────────────────────────────────────────────────────────────
Given('je suis sur la page de devis', async function () {
  await this.page.goto(this.baseUrl + '/');
  await expect(this.page.locator('#material option')).not.toHaveCount(0); // catalogue chargé
});

Given('je suis sur la boutique', async function () {
  await this.page.goto(this.baseUrl + '/boutique');
  await expect(this.page.locator('.product')).not.toHaveCount(0);
});

When('je vais sur la boutique', async function () {
  await closeCart(this.page);
  await this.page.getByRole('link', { name: 'Boutique', exact: true }).click();
  await expect(this.page.locator('.product')).not.toHaveCount(0);
});

When('je vais sur la page de devis', async function () {
  await closeCart(this.page);
  await this.page.locator('.site-header nav a').first().click(); // « Devis sur mesure », abrégé en « Devis » sur téléphone
});

When('je recharge la page', async function () {
  await this.page.reload();
});

// ── Dépôt de fichier ───────────────────────────────────────────────────────
When('je dépose le fichier STL d\'un cube de {int} mm', async function (size) {
  await this.page.setInputFiles('#file-input', stlFile(size));
});

When('je dépose le fichier STEP d\'un cube de 10 mm', async function () {
  await this.page.setInputFiles('#file-input', stepFile());
});

When('je dépose le fichier OBJ d\'un cube de {int} mm', async function (size) {
  await this.page.setInputFiles('#file-input', objFile(size));
});

When('je dépose le fichier STL d\'un cube troué', async function () {
  await this.page.setInputFiles('#file-input', holedStlFile());
});

When('je choisis l\'unité {string}', async function (label) {
  await this.page.locator('#unit').selectOption({ label });
});

Then('un avertissement sur la pièce contient {string}', async function (text) {
  await expect(this.page.locator('#mesh-warnings')).toContainText(text);
});

Then('aucun avertissement sur la pièce n\'est affiché', async function () {
  await expect(this.page.locator('#mesh-warnings')).toHaveCount(0);
});

When('je dépose un cube STL nommé {string}', async function (name) {
  this.uploadedFile = stlFile(20, name);        // gardé pour comparer avec ce que reçoit l'atelier
  await this.page.setInputFiles('#file-input', this.uploadedFile);
});

Then('le panier confirme l\'envoi du fichier {string} à l\'atelier', async function (name) {
  await expect(drawer(this.page).locator('.uploads li[data-state="sent"]')).toContainText(name);
});

When('je dépose un fichier {string} illisible', async function (name) {
  await this.page.setInputFiles('#file-input', brokenFile(name));
});

When('je charge la pièce d\'exemple', async function () {
  await loadDemo(this);
});

Given('j\'ai chargé la pièce d\'exemple', async function () {
  await loadDemo(this);
});

Then('le fichier affiché est {string}', async function (name) {
  await expect(this.page.locator('#file-name')).toHaveText(name);
});

Then('les dimensions affichées sont {string}', async function (dims) {
  await expect(this.page.locator('#dims')).toHaveText(dims, { timeout: 20_000 }); // le lecteur STEP met quelques secondes à se charger
});

Then('la zone de dépôt de fichier est visible', async function () {
  await expect(this.page.locator('#dropzone')).toBeVisible();
});

Then('le message d\'erreur {string} est affiché', async function (message) {
  await expect(this.page.locator('#load-error')).toHaveText(message);
});

// ── Position ───────────────────────────────────────────────────────────────
When('je tourne la pièce de 90° autour de l\'axe {word}', async function (axis) {
  await remember(this);
  await this.page.locator(`[data-rot="${axis.toLowerCase()}+"]`).click();
});

When('je demande l\'orientation automatique', async function () {
  await remember(this);
  await this.page.locator('#auto-orient').click();
});

When('je réinitialise la position', async function () {
  await this.page.locator('#reset-orient').click();
});

When('je règle l\'échelle à {int} %', async function (percent) {
  await remember(this);
  await this.page.locator('#scale').fill(String(percent));
});

Then('un message indique que la pièce dépasse le volume imprimable', async function () {
  await expect(this.page.locator('#fit-warning')).toContainText('dépasse le volume imprimable');
});

// ── Supports ───────────────────────────────────────────────────────────────
When('je désactive les supports', async function () {
  await remember(this);
  await this.page.locator('#supports-on').uncheck();
});

When('j\'active les supports', async function () {
  await waitForNewTotal(this); // laisse arriver le prix « sans supports » avant de comparer
  await remember(this);
  await this.page.locator('#supports-on').check();
});

Then('des supports sont générés', async function () {
  await expect(this.page.locator('#support-info')).toContainText('Supports générés');
  await expect(this.page.locator('#legend')).toBeVisible();
});

Then('aucun support n\'est nécessaire', async function () {
  await expect(this.page.locator('#support-info')).toContainText('Aucun support nécessaire');
});

Then('un avertissement signale le risque d\'impression sans supports', async function () {
  await expect(this.page.locator('#support-info')).toContainText('risque d’échouer sans supports');
});

Then('le retrait des supports est facturé', async function () {
  await expect(this.page.locator('#est-support')).toContainText('€');
});

Then('le retrait des supports n\'est pas facturé', async function () {
  await totalCents(this.page);
  await expect(this.page.locator('#est-support')).toHaveText('—');
});

// ── Estimation ─────────────────────────────────────────────────────────────
When('je choisis la matière {string}', async function (label) {
  await remember(this);
  await this.page.locator('#material').selectOption({ label });
});

When('je choisis la qualité {string}', async function (label) {
  await remember(this);
  await this.page.locator('#quality').selectOption({ label });
});

When('je règle le remplissage à {int} %', async function (percent) {
  await remember(this);
  await this.page.locator('#infill').fill(String(percent));
});

When('je règle la quantité à {int}', async function (qty) {
  await remember(this);
  await this.page.locator('#qty').fill(String(qty));
  this.qty = qty;
});

Then('un prix total est affiché', async function () {
  expect(await totalCents(this.page)).toBeGreaterThan(0);
});

Then('aucun prix n\'est proposé', async function () {
  await expect(total(this.page)).toHaveText('—');
});

When('je note le prix total du devis', async function () {
  await totalCents(this.page);
  await remember(this);
});

Then('le prix total a baissé', async function () {
  expect(await waitForNewTotal(this)).toBeLessThan(this.previousTotal);
});

Then('le prix total a augmenté', async function () {
  expect(await waitForNewTotal(this)).toBeGreaterThan(this.previousTotal);
});

Then('la remise affichée est {string}', async function (label) {
  await expect(this.page.locator('#est-discount')).toHaveText(label);
});

Then('le détail de l\'estimation indique le poids, la durée, la matière et le temps machine', async function () {
  await expect(this.page.locator('#est-weight')).toHaveText(/^\d+,\d g$/);
  await expect(this.page.locator('#est-time')).toHaveText(/^(\d+ h \d{2}|\d+ min)$/);
  await expect(this.page.locator('#est-material')).toContainText('€');
  await expect(this.page.locator('#est-machine')).toContainText('€');
});

Then('le total est égal au prix unitaire multiplié par la quantité plus la préparation', async function () {
  const qty = this.qty ?? 1;
  await expect.poll(async () => {
    const [unit, setup, sum] = await Promise.all(['#est-unit', '#est-setup', '#est-total'].map((s) => this.page.locator(s).innerText()));
    return sum.includes('€') ? parseEuro(sum) - (parseEuro(unit) * qty + parseEuro(setup)) : null;
  }).toBe(0);
});

Then('l\'ajout au panier est impossible', async function () {
  await expect(this.page.locator('#add-cart')).toBeDisabled();
});

Then('le procédé {string} est disponible', async function (label) {
  await expect(this.page.locator('#tech-tabs button', { hasText: label })).toBeEnabled();
});

Then('le procédé {string} est annoncé comme bientôt disponible', async function (label) {
  const tab = this.page.locator('#tech-tabs button', { hasText: label });
  await expect(tab).toBeDisabled();
  await expect(tab).toContainText('bientôt');
});

// ── Boutique et panier ─────────────────────────────────────────────────────
const product = (page, name) => page.locator('.product', { has: page.getByRole('heading', { name, exact: true }) });

When('je filtre la catégorie {string}', async function (category) {
  await this.page.locator('#filters').getByRole('button', { name: category, exact: true }).click();
});

When('j\'ajoute le produit {string} au panier', async function (name) {
  await closeCart(this.page);
  await product(this.page, name).getByRole('button', { name: 'Ajouter' }).click();
  await expect(cartTotal(this.page)).toContainText('€');
});

When('j\'ajoute le produit {string} en {string} au panier', async function (name, color) {
  await closeCart(this.page);
  await product(this.page, name).locator('select.color').selectOption({ label: color });
  await product(this.page, name).getByRole('button', { name: 'Ajouter' }).click();
});

When('j\'ajoute la pièce au panier', async function () {
  await expect(this.page.locator('#add-cart')).toBeEnabled(); // le prix affiché est à jour
  this.quotedTotal = await totalCents(this.page);
  await this.page.locator('#add-cart').click();
  await expect(drawer(this.page)).toBeVisible();
});

When('j\'ouvre le panier', async function () {
  await this.page.locator('#cart-btn').click();
  await expect(drawer(this.page)).toBeVisible();
});

When('j\'augmente la quantité de la ligne {int}', async function (n) {
  await drawer(this.page).locator('.cart-item').nth(n - 1).getByRole('button', { name: 'Augmenter' }).click();
});

When('je retire la ligne {int} du panier', async function (n) {
  await drawer(this.page).locator('.cart-item').nth(n - 1).getByRole('button', { name: 'Retirer' }).click();
});

Then('{int} produits sont affichés', async function (count) {
  await expect(this.page.locator('.product')).toHaveCount(count);
});

Then('tous les produits affichés sont de la catégorie {string}', async function (category) {
  for (const tag of await this.page.locator('.product .tag').allInnerTexts()) expect(tag.toLowerCase()).toBe(category.toLowerCase());
});

Then('le panier contient {int} article(s)', async function (count) {
  await expect(this.page.locator('#cart-count')).toHaveText(String(count));
});

Then('le panier comporte {int} ligne(s)', async function (count) {
  await expect(this.page.locator('.cart-item')).toHaveCount(count);
});

Then('le panier affiche la ligne {string}', async function (name) {
  await expect(drawer(this.page).locator('.cart-item strong', { hasText: name })).toHaveText(name);
});

Then('le panier affiche la ligne {string} avec le détail {string}', async function (name, details) {
  const line = drawer(this.page).locator('.cart-item', { hasText: name });
  await expect(line.locator('.muted')).toHaveText(details);
});

Then('le total du panier est {string}', async function (amount) {
  await expect.poll(async () => {
    const text = await cartTotal(this.page).innerText();
    return text.includes('€') ? parseEuro(text) : null;
  }).toBe(parseEuro(amount));
});

Then('le total du panier est celui annoncé par le devis', async function () {
  await expect.poll(async () => {
    const text = await cartTotal(this.page).innerText();
    return text.includes('€') ? parseEuro(text) : null;
  }).toBe(this.quotedTotal);
});

Then('le panier est vide', async function () {
  await expect(this.page.locator('.cart-item')).toHaveCount(0);
  await expect(this.page.locator('#cart-count')).toHaveCount(0);
});

// ── Commande ───────────────────────────────────────────────────────────────
When('je valide la commande', async function () {
  await expect(cartTotal(this.page)).toContainText('€');
  this.cartTotal = parseEuro(await cartTotal(this.page).innerText());
  this.ordersBefore = this.server.countOrders();
  await drawer(this.page).locator('#order-email').fill(CLIENT_EMAIL);
  await drawer(this.page).getByRole('button', { name: 'Valider la commande' }).click();
});

When('je saisis l\'adresse e-mail {string} pour la commande', async function (email) {
  await expect(cartTotal(this.page)).toContainText('€');
  this.ordersBefore = this.server.countOrders();
  await drawer(this.page).locator('#order-email').fill(email);
});

Then('la commande ne peut pas être validée', async function () {
  await expect(drawer(this.page).getByRole('button', { name: 'Valider la commande' })).toBeDisabled();
});

Then('le panier explique à quoi sert l\'adresse e-mail', async function () {
  await expect(drawer(this.page).locator('.contact-note')).toContainText('uniquement à vous recontacter');
});

Then('la commande est enregistrée avec un numéro', async function () {
  await expect(drawer(this.page).locator('.order-id')).toHaveText(/^[0-9A-F]{8}$/);
});

Then('le total confirmé est celui que le panier affichait', async function () {
  expect(parseEuro(await drawer(this.page).locator('.order-total').innerText())).toBe(this.cartTotal);
});

Then('une commande supplémentaire existe en base de données', async function () {
  expect(this.server.countOrders()).toBe(this.ordersBefore + 1);
});

async function tamperCart(world, order) {
  world.ordersBefore = world.server.countOrders();
  await world.page.goto(world.baseUrl + '/boutique');
  await world.page.evaluate(([key, value]) => localStorage.setItem(key, value), [
    CART_KEY,
    JSON.stringify([{ key: 'trafic', name: 'Crochet mural', details: 'Noir', order }]),
  ]);
  await world.page.reload();
  await expect(world.page.locator('.product')).not.toHaveCount(0);
}

Given('mon panier a été modifié à la main pour imposer un prix de {int} centime(s) au produit {string}', async function (cents, id) {
  await tamperCart(this, { type: 'product', id, color: 'noir', qty: 1, unitCents: cents, totalCents: cents });
});

Given('mon panier a été modifié à la main pour contenir le produit inconnu {string}', async function (id) {
  await tamperCart(this, { type: 'product', id, color: 'noir', qty: 1 });
});

Then('la commande est refusée avec le message {string}', async function (message) {
  await expect(drawer(this.page).getByRole('alert')).toHaveText(message);
});

Then('la validation de la commande est impossible', async function () {
  await expect(drawer(this.page).getByRole('button', { name: 'Valider la commande' })).toBeDisabled();
});

Then('aucune commande n\'est enregistrée en base de données', async function () {
  expect(this.server.countOrders()).toBe(this.ordersBefore);
});

// ── Qualité transverse ─────────────────────────────────────────────────────
Then('aucun script injecté n\'a été exécuté', async function () {
  expect(await this.page.evaluate(() => window.pirate)).toBeUndefined();
  expect(await this.page.locator('.cart-item img').count()).toBe(0);
});

Then('aucune erreur technique n\'est survenue', async function () {
  expect(this.problems).toEqual([]);
});

Then('la page tient dans la largeur de l\'écran', async function () {
  const overflow = await this.page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});
