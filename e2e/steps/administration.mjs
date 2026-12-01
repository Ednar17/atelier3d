// Étapes des scénarios d'administration : le gérant règle ses prix et son catalogue.
import { After, Before, Given, Then, When } from '@cucumber/cucumber';
import { expect } from '@playwright/test';
import { ADMIN_PASSWORD, CLIENT_EMAIL } from '../support/fixtures.mjs';

const TEST_PRODUCT = 'dessous-de-verre';
const slug = (name) => name.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
const row = (page, name) => page.locator(`#admin-products tr[data-id="${slug(name)}"]`);
const message = (page) => page.locator('#admin-message');

/** Appel direct à l'API d'administration, avec les cookies du navigateur du scénario. */
async function api(world, method, path, data) {
  return world.context.request[method](`${world.baseUrl}/api/admin/${path}`, data === undefined ? {} : { data });
}

async function withAdminSession(world, action) {
  await api(world, 'post', 'login', { username: 'admin', password: ADMIN_PASSWORD });
  try {
    return await action();
  } finally {
    await world.context.clearCookies();
  }
}

// Chaque scénario part des mêmes tarifs et réglages machine et les retrouve à la fin, quoi qu'il se soit passé.
Before({ tags: '@administration' }, async function () {
  const state = await withAdminSession(this, async () => (await api(this, 'get', 'state')).json());
  this.initialPricing = state.pricing;
  this.initialPrinter = state.printer;
  this.initialContent = state.content;
  this.initialPhotos = state.gallery.map((p) => p.id);
  const { invoiceNext: _n, paymentEnabled: _e, paymentProvider: _p, shippingTiers, ...shop } = state.shop;
  this.initialShop = { ...shop, shippingTiers: shippingTiers.map(([maxGrams, priceCents]) => ({ maxGrams, priceCents })) };
});

After({ tags: '@administration' }, async function () {
  await withAdminSession(this, async () => {
    await api(this, 'put', 'pricing', this.initialPricing);
    await api(this, 'put', 'printer', this.initialPrinter);
    await api(this, 'put', 'shop', this.initialShop);
    await api(this, 'put', 'content', this.initialContent);
    const { gallery } = await (await api(this, 'get', 'state')).json();
    for (const photo of gallery.filter((p) => !this.initialPhotos.includes(p.id))) await api(this, 'delete', `gallery/${photo.id}`);
    await api(this, 'delete', `products/${TEST_PRODUCT}`);
  });
});

async function login(world, password) {
  await world.page.goto(world.baseUrl + '/admin');
  await world.page.locator('#admin-username').fill(world.adminUsername ?? 'admin');
  await world.page.locator('#admin-password').fill(password);
  await world.page.locator('#admin-login').click();
}

async function openTab(page, tab) {
  await page.locator(`.admin-tabs [data-tab="${tab}"]`).click();
}

// ── Connexion ──────────────────────────────────────────────────────────────
Given('je suis sur la page d\'administration', async function () {
  await this.page.goto(this.baseUrl + '/admin');
  await expect(this.page.locator('#admin-password')).toBeVisible();
});

When('je saisis le mot de passe administrateur {string}', async function (password) {
  await this.page.locator('#admin-username').fill('admin');
  await this.page.locator('#admin-password').fill(password);
  await this.page.locator('#admin-login').click();
});

Given('je suis connecté à l\'administration', async function () {
  await login(this, ADMIN_PASSWORD);
  await expect(this.page.locator('#admin-pricing')).toBeVisible();
});

When('je me connecte à l\'administration', async function () {
  await login(this, ADMIN_PASSWORD);
  await expect(this.page.locator('#admin-pricing')).toBeVisible();
});

When('je me déconnecte de l\'administration', async function () {
  await this.page.locator('#admin-logout').click();
  await expect(this.page.locator('#admin-password')).toBeVisible();
});

When('je recharge l\'administration', async function () {
  await this.page.reload();
  await expect(this.page.locator('#admin-pricing')).toBeVisible();   // la session a survécu au rechargement
});

Then('l\'administration affiche le message {string}', async function (text) {
  await expect(message(this.page)).toHaveText(text);
});

Then('l\'administration affiche un message commençant par {string}', async function (text) {
  await expect(message(this.page)).toContainText(text);
});

Then('les réglages de l\'atelier ne sont pas visibles', async function () {
  await expect(this.page.locator('#admin-pricing')).toHaveCount(0);
  await expect(this.page.locator('.admin-tabs')).toHaveCount(0);
});

When('un visiteur interroge directement les réglages de l\'administration', async function () {
  await this.context.clearCookies();
  this.directAnswers = [];
  for (const path of ['state', 'orders', 'session']) {
    const response = await api(this, 'get', path);
    this.directAnswers.push({ status: response.status(), body: await response.text() });
  }
  const write = await api(this, 'put', 'products/crochet', { name: 'Gratuit', category: 'x', priceCents: 0 });
  this.directAnswers.push({ status: write.status(), body: await write.text() });
});

Then('la réponse est un refus sans aucune donnée', async function () {
  for (const answer of this.directAnswers) {
    expect(answer.status).toBe(401);
    expect(answer.body).toBe('{"error":"Connexion requise."}');
  }
});

// ── Produits ───────────────────────────────────────────────────────────────
When('j\'ajoute au catalogue le produit {string} en catégorie {string} au prix de {string} euros', async function (name, category, price) {
  await openTab(this.page, 'products');
  const draft = this.page.locator('#admin-products tr.new');
  await draft.locator('.f-name').fill(name);
  await draft.locator('.f-category').fill(category);
  await draft.locator('.f-priceCents').fill(price.replace(',', '.'));
  await draft.locator('.f-priceCents').blur();
  await draft.locator('.create').click();
  await expect(row(this.page, name)).toBeVisible();
});

Given('le produit {string} existe au prix de {string} euros', async function (name, price) {
  const body = { name, category: 'Maison', priceCents: Math.round(Number(price.replace(',', '.')) * 100), icon: 'box', description: '', active: true };
  expect((await api(this, 'put', `products/${slug(name)}`, body)).status()).toBe(200);
  await this.page.reload();
  await openTab(this.page, 'products');
  await expect(row(this.page, name)).toBeVisible();
});

When('je fixe le prix du produit {string} à {string} euros', async function (name, price) {
  const input = row(this.page, name).locator('.f-priceCents');
  await input.fill(price.replace(',', '.'));
  await input.blur();
  await row(this.page, name).locator('.save').click();
  await expect(message(this.page)).toHaveText(`« ${name} » enregistré.`);
});

When('je retire de la vente le produit {string}', async function (name) {
  await row(this.page, name).locator('.f-active').uncheck();
  await row(this.page, name).locator('.save').click();
  await expect(message(this.page)).toHaveText(`« ${name} » enregistré.`);
});

When('je supprime du catalogue le produit {string}', async function (name) {
  await row(this.page, name).locator('.delete').click();
  await expect(row(this.page, name)).toHaveCount(0);
});

When('je reviens à l\'administration des produits', async function () {
  await this.page.goto(this.baseUrl + '/admin');
  await openTab(this.page, 'products');
});

Then('l\'administration liste toujours le produit {string}', async function (name) {
  await expect(row(this.page, name)).toBeVisible();
  await expect(row(this.page, name).locator('.f-active')).not.toBeChecked();
});

Then('la boutique propose {string} au prix de {string}', async function (name, price) {
  const card = this.page.locator('.product', { hasText: name });
  await expect(card.locator('.price')).toHaveText(price.replace(' €', ' €'));
});

Then('la boutique ne propose pas {string}', async function (name) {
  await expect(this.page.locator('.product')).not.toHaveCount(0);
  await expect(this.page.locator('.product', { hasText: name })).toHaveCount(0);
});

Then('le total du panier est de {string}', async function (price) {
  await expect(this.page.locator('.cart-drawer.open .cart-total')).toHaveText(price.replace(' €', ' €'));
});

// ── Tarifs ─────────────────────────────────────────────────────────────────
When('je fixe les frais de préparation à {string} euros', async function (price) {
  const input = this.page.locator('#p-setup');
  await input.fill(price.replace(',', '.'));
  await input.blur();
  await this.page.locator('#save-pricing').click();
});

When('j\'ouvre la page de devis', async function () {
  await this.page.goto(this.baseUrl + '/');
  await expect(this.page.locator('#material option')).not.toHaveCount(0);
});

Then('le devis indique des frais de préparation de {string}', async function (price) {
  await expect(this.page.locator('#est-setup')).toHaveText(price.replace(' €', ' €'));
});

// ── Machine ────────────────────────────────────────────────────────────────
When('je règle la correction de la durée de la machine à {string}', async function (factor) {
  await this.page.goto(this.baseUrl + '/admin');
  await openTab(this.page, 'printer');
  const input = this.page.locator('#m-time');
  await input.fill(factor.replace(',', '.'));
  await input.blur();
  await this.page.locator('#save-printer').click();
});

When('je règle la première tranche de remise à {int} pièce', async function (quantity) {
  const input = this.page.locator('#tiers .tier-qty').first();
  await input.fill(String(quantity));
  await input.blur();
  await this.page.locator('#save-pricing').click();
});

Then('la première tranche de remise commence à {int} pièces', async function (quantity) {
  await expect(this.page.locator('#tiers .tier-qty').first()).toHaveValue(String(quantity));
});

// ── Commandes ──────────────────────────────────────────────────────────────
When('j\'ouvre l\'onglet {string} de l\'administration', async function (label) {
  await this.page.locator('.admin-tabs').getByRole('button', { name: label, exact: true }).click();
});

Then('la liste des commandes contient une commande de {string}', async function (name) {
  await expect(this.page.locator('#admin-orders .admin-order').first()).toBeVisible();
  await expect(this.page.locator('#admin-orders .admin-order', { hasText: name }).first()).toBeVisible();
  await expect(this.page.locator('#orders-total')).toContainText('commande');
});

Then('cette commande indique l\'adresse e-mail du client', async function () {
  const link = this.page.locator('#admin-orders .admin-order').first().locator('.customer-email');
  await expect(link).toHaveText(CLIENT_EMAIL);
  await expect(link).toHaveAttribute('href', `mailto:${CLIENT_EMAIL}`);
});

Then('je télécharge depuis la commande la plus récente le fichier envoyé par le client', async function () {
  const link = this.page.locator('#admin-orders .admin-order').first().locator('a.download');
  await expect(link).toHaveAttribute('download', '');
  this.downloadUrl = `${this.baseUrl}/${await link.getAttribute('href')}`;
  const response = await this.context.request.get(this.downloadUrl);    // avec la session du gérant
  expect(response.status()).toBe(200);
  expect(response.headers()['content-disposition']).toContain('attachment');
  expect(Buffer.compare(await response.body(), this.uploadedFile.buffer)).toBe(0);
});

Then('le fichier de cette commande n\'est plus téléchargeable', async function () {
  await expect(message(this.page)).toContainText('fichiers du client compris');
  expect((await this.context.request.get(this.downloadUrl)).status()).toBe(404);
});

When('je supprime la commande la plus récente', async function () {
  const first = this.page.locator('#admin-orders .admin-order').first();
  await expect(first).toBeVisible();
  this.ordersBeforeDelete = this.server.countOrders();
  this.deletedOrder = await first.getAttribute('data-id');
  await first.locator('.delete-order').click();
});

Then('une commande de moins existe en base de données', async function () {
  await expect(this.page.locator(`#admin-orders .admin-order[data-id="${this.deletedOrder}"]`)).toHaveCount(0);
  expect(this.server.countOrders()).toBe(this.ordersBeforeDelete - 1);
});

Then('l\'administration m\'invite à remplacer les identifiants de départ', async function () {
  await expect(this.page.locator('#admin-provisional')).toContainText('identifiants de départ');
  await this.page.locator('#admin-provisional button').click();
  await expect(this.page.locator('#acc-username')).toHaveValue('admin');
  await expect(this.page.locator('#acc-current')).toBeVisible();
});
