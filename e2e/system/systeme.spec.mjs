// Tests système : exigences transverses (sécurité, intégration, performance, mobile)
// vérifiées sur l'application assemblée, dans un vrai navigateur.
import { expect, test } from '@playwright/test';
import { parseEuro, stepFile, stlFile } from '../support/fixtures.mjs';
import { countOrders as countOrdersIn } from '../support/server.mjs';

const countOrders = () => countOrdersIn(process.env.E2E_DB_URL);

/** Collecte les erreurs JavaScript et les violations de politique de sécurité de la page. */
function watch(page) {
  const problems = [];
  page.on('pageerror', (e) => problems.push(`exception : ${e.message}`));
  page.on('console', (m) => m.type() === 'error' && problems.push(`console : ${m.text()}`));
  return problems;
}

// Le service worker est écarté partout sauf dans les tests d'installation : il répondrait à la
// place du réseau et masquerait ce que l'on veut observer (en-têtes, pannes simulées).
test.use({ serviceWorkers: 'block' });

test.describe('Sécurité', () => {
  test('toutes les pages portent les en-têtes de sécurité, sans inline ni eval', async ({ request }) => {
    for (const path of ['/', '/boutique', '/api/config']) {
      const h = (await request.get(path)).headers();
      expect(h['content-security-policy'], path).toContain("script-src 'self';");
      expect(h['content-security-policy'], path).not.toContain('unsafe');
      expect(h['x-content-type-options']).toBe('nosniff');
      expect(h['x-frame-options']).toBe('DENY');
      expect(h['referrer-policy']).toBe('no-referrer');
    }
  });

  test('la politique de sécurité ne bloque rien et aucune erreur n’apparaît', async ({ page }) => {
    const problems = watch(page);
    await page.goto('/');
    await page.locator('#demo-btn').click();
    await expect(page.locator('#est-total')).toContainText('€');
    await page.goto('/boutique');
    await expect(page.locator('.product')).toHaveCount(8);
    expect(problems).toEqual([]);
  });

  test('le lecteur STEP fonctionne dans son worker isolé, page stricte', async ({ page }) => {
    const problems = watch(page);
    await page.goto('/');
    await expect(page.locator('#material option')).not.toHaveCount(0);
    await page.setInputFiles('#file-input', stepFile());
    await expect(page.locator('#dims')).toHaveText('10,0 × 10,0 × 10,0 mm', { timeout: 30_000 });
    expect(problems).toEqual([]);
  });

  test('l’API refuse un prix imposé, une origine étrangère et un corps trop gros', async ({ request }) => {
    const item = { type: 'product', id: 'crochet', color: 'noir', qty: 1 };
    const before = countOrders();
    expect((await request.post('/api/orders', { data: { contact: { email: 'camille.martin@exemple.fr' }, items: [{ ...item, unitCents: 1 }] } })).status()).toBe(422);
    expect((await request.post('/api/orders', { data: { contact: { email: 'camille.martin@exemple.fr' }, items: [item] }, headers: { origin: 'https://pirate.example' } })).status()).toBe(403);
    expect((await request.post('/api/orders', { data: 'x'.repeat(70_000), headers: { 'content-type': 'application/json' } })).status()).toBe(413);
    expect((await request.post('/api/orders', { data: { contact: { email: 'camille.martin@exemple.fr' }, items: [{ ...item, id: "x' OR 1=1 --" }] } })).status()).toBe(422);
    expect(countOrders()).toBe(before);
  });

  test('aucun fichier du serveur n’est accessible depuis le web', async ({ request }) => {
    for (const path of ['/../backend/app/main.py', '/%2e%2e/%2e%2e/backend/app/main.py', '/..%2f..%2fpackage.json', '/atelier3d.db', '/.env', '/docs', '/openapi.json']) {
      const body = await (await request.get(path)).text();
      expect(body, path).not.toContain('FastAPI(');
      expect(body, path).not.toContain('"devDependencies"');
      expect(body, path).not.toContain('SQLite format');
      expect(body, path).not.toContain('swagger');
    }
  });
});

test.describe('Intégration navigateur ↔ API ↔ base', () => {
  test('une commande passée dans le navigateur est enregistrée en base au prix du serveur', async ({ page }) => {
    await page.goto('/');
    await page.setInputFiles('#file-input', stlFile(30));
    await expect(page.locator('#add-cart')).toBeEnabled();
    const quoted = parseEuro(await page.locator('#est-total').innerText());
    await page.locator('#add-cart').click();
    const total = page.locator('.cart-drawer.open .cart-total');
    await expect(total).toContainText('€');
    expect(parseEuro(await total.innerText())).toBe(quoted);

    const before = countOrders();
    await page.locator('#order-email').fill('camille.martin@exemple.fr');
    await page.getByRole('button', { name: 'Valider la commande' }).click();
    await expect(page.locator('.order-id')).toHaveText(/^[0-9A-F]{8}$/);
    expect(parseEuro(await page.locator('.order-total').innerText())).toBe(quoted);
    expect(countOrders()).toBe(before + 1);
  });

  test('une adresse profonde est servie directement et une adresse inconnue ramène à l’accueil', async ({ page }) => {
    await page.goto('/boutique');
    await expect(page.getByRole('heading', { name: 'La boutique' })).toBeVisible();
    await page.goto('/page-qui-n-existe-pas');
    await expect(page.locator('#dropzone')).toBeVisible();
  });

  test('si l’API tombe, le client en est informé sans page blanche', async ({ page }) => {
    await page.route('**/api/quotes/print', (route) => route.abort());
    await page.goto('/');
    await page.locator('#demo-btn').click();
    await expect(page.getByText('Prix momentanément indisponible')).toBeVisible();
    await expect(page.locator('#add-cart')).toBeDisabled();
  });
});

test.describe('Performance', () => {
  test('la boutique ne télécharge pas le moteur 3D', async ({ page }) => {
    let bytes = 0;
    const scripts = [];
    page.on('response', async (r) => {
      if (r.request().resourceType() !== 'script') return;
      scripts.push(r.url());
      bytes += (await r.body().catch(() => Buffer.alloc(0))).length;
    });
    await page.goto('/boutique');
    await expect(page.locator('.product')).toHaveCount(8);
    await page.waitForLoadState('networkidle');
    expect(bytes, scripts.join('\n')).toBeLessThan(400_000);
  });

  test('les fichiers versionnés sont mis en cache longue durée, jamais les prix', async ({ page, request }) => {
    const hashed = [];
    page.on('response', (r) => /-[A-Za-z0-9_-]{8}\.(js|css)$/.test(r.url()) && hashed.push(r));
    await page.goto('/');
    expect(hashed.length).toBeGreaterThan(0);
    for (const r of hashed) expect(r.headers()['cache-control']).toContain('immutable');
    // Le catalogue public se garde une minute ; un devis, jamais.
    expect((await request.get('/api/config')).headers()['cache-control']).toBe('public, max-age=60');
    const quote = await request.post('/api/orders/quote', { data: { items: [{ type: 'product', id: 'crochet', color: 'noir', qty: 1 }] } });
    expect(quote.headers()['cache-control']).toBe('no-store');
    expect((await request.get('/')).headers()['cache-control']).toBe('no-cache');
  });

  test('un cube est chiffré en moins de trois secondes', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('#material option')).not.toHaveCount(0);
    const start = Date.now();
    await page.setInputFiles('#file-input', stlFile(40));
    await expect(page.locator('#est-total')).toContainText('€');
    expect(Date.now() - start).toBeLessThan(3000);
  });
});

test.describe('Mobile et installation', () => {
  test.use({ serviceWorkers: 'allow' });

  test('aucun défilement horizontal, du haut de la page au configurateur', async ({ page }) => {
    for (const path of ['/', '/boutique']) {
      await page.goto(path);
      await page.waitForLoadState('networkidle');
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), path).toBeLessThanOrEqual(1);
    }
  });

  test('le site est installable : manifeste valide et icônes disponibles', async ({ page, request }) => {
    await page.goto('/');
    const href = await page.locator('link[rel="manifest"]').getAttribute('href');
    const manifest = await (await request.get('/' + href)).json();
    expect(manifest.short_name).toBe('Atelier 3D');
    expect(manifest.display).toBe('standalone');
    expect(manifest.icons.some((i) => i.sizes === '512x512')).toBe(true);
    for (const icon of manifest.icons) expect((await request.get('/' + icon.src)).ok(), icon.src).toBe(true);
  });

  test('le site redémarre hors connexion après une première visite', async ({ page, context, browserName }) => {
    // Le moteur WebKit fourni par Playwright plante quand on recharge une page hors connexion
    // (« WebKit encountered an internal error ») : ce point reste à vérifier sur un vrai iPhone.
    test.skip(browserName === 'webkit', 'non vérifiable avec le WebKit de test : à contrôler sur un vrai iPhone');
    await page.goto('/boutique');
    await page.evaluate(() => navigator.serviceWorker.ready);
    // On attend que le service worker ait mis l'application en cache.
    await expect.poll(() => page.evaluate(async () => (await caches.keys()).length), { timeout: 40_000 }).toBeGreaterThan(0);
    await page.reload(); // désormais servi par le service worker
    await expect(page.locator('.product')).toHaveCount(8);
    await context.setOffline(true);
    await page.reload();
    await expect(page.getByRole('link', { name: 'Boutique', exact: true })).toBeVisible();
    await context.setOffline(false);
  });
});
