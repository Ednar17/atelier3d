import { provideHttpClient, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed, fakeAsync, tick } from '@angular/core/testing';
import { CartItem, CartService, MAX_QTY, mergeItem, sanitizeItems } from './cart.service';

const item = (over: Partial<CartItem> = {}, qty = 2): CartItem => ({
  key: 'product:crochet:noir', name: 'Crochet mural', details: 'Noir',
  order: { type: 'product', id: 'crochet', color: 'noir', qty }, ...over,
});

describe('panier — fonctions pures', () => {
  it('garde une ligne valide', () => {
    expect(sanitizeItems([item()]).length).toBe(1);
  });

  it('rejette tout ce qui n’est pas un tableau de lignes bien formées', () => {
    for (const bad of [null, undefined, 'x', 42, {}, [null], [[]], ['x']]) expect(sanitizeItems(bad)).toEqual([]);
  });

  it('écarte les lignes falsifiées', () => {
    const bad = [
      item({}, 0), item({}, 1.5), item({}, 100000), item({ name: '' }), item({ name: 42 as unknown as string }),
      item({ order: null as unknown as CartItem['order'] }),
      item({ order: { type: 'gratuit', qty: 1 } as unknown as CartItem['order'] }),
      item({ order: { type: 'product', id: 'x', color: 'y', qty: '2' } as unknown as CartItem['order'] }),
    ];
    expect(sanitizeItems(bad)).toEqual([]);
  });

  it('plafonne le nombre de lignes et ne recopie que les champs connus', () => {
    const many = Array.from({ length: 80 }, (_, i) => ({ ...item({ key: 'k' + i }), unitPrice: 0.01 }));
    const out = sanitizeItems(many);
    expect(out.length).toBe(50);
    expect('unitPrice' in out[0]).toBeFalse();
  });

  it('additionne les quantités d’une même référence sans modifier l’original', () => {
    const before = [item()];
    const after = mergeItem(before, item({}, 3));
    expect(after.length).toBe(1);
    expect(after[0].order.qty).toBe(5);
    expect(before[0].order.qty).toBe(2);
  });

  it('refuse une ligne de plus quand le panier est plein, mais fusionne toujours une référence connue', () => {
    const full = Array.from({ length: 50 }, (_, i) => item({ key: 'k' + i }));
    expect(mergeItem(full, item({ key: 'nouvelle' }))).toBe(full);
    const merged = mergeItem(full, item({ key: 'k49' }, 1));
    expect(merged.length).toBe(50);
    expect(merged[49].order.qty).toBe(3);
    expect(merged[0]).toBe(full[0]);                 // les autres lignes ne sont pas recopiées
  });

  it('ajoute une ligne pour une autre référence et plafonne la quantité', () => {
    expect(mergeItem([item()], item({ key: 'autre' })).length).toBe(2);
    expect(mergeItem([item({}, 499)], item({}, 10))[0].order.qty).toBe(MAX_QTY);
  });
});

describe('CartService', () => {
  let cart: CartService;
  let http: HttpTestingController;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: [provideHttpClient(withXhr()), provideHttpClientTesting()] });
  });

  // Le service est créé dans le test lui-même : son premier minuteur (debounce) naît ainsi
  // sous l'horloge simulée de fakeAsync, et non sous l'horloge réelle du beforeEach.
  function start(): void {
    cart = TestBed.inject(CartService);
    http = TestBed.inject(HttpTestingController);
    http.expectOne('api/config').flush({});
    TestBed.flushEffects();
  }

  it('demande le prix au serveur sans jamais envoyer de montant', fakeAsync(() => {
    start();
    tick(200);
    cart.add(item());
    TestBed.flushEffects();
    tick(200);
    const req = http.expectOne('api/orders/quote');
    expect(req.request.body).toEqual({ items: [{ type: 'product', id: 'crochet', color: 'noir', qty: 2 }] });
    expect(JSON.stringify(req.request.body)).not.toMatch(/price|cents/i);
    req.flush({ lines: [{ totalCents: 980 }], totalCents: 980, currency: 'EUR', needsReview: false });
    expect(cart.quote()?.totalCents).toBe(980);
    expect(cart.count()).toBe(2);
  }));

  it('regroupe des clics rapides en un seul appel serveur', fakeAsync(() => {
    start();
    tick(200);
    cart.add(item());
    TestBed.flushEffects();
    for (let q = 3; q <= 6; q++) { cart.setQty(0, q); TestBed.flushEffects(); tick(20); }
    tick(200);
    const req = http.expectOne('api/orders/quote');
    expect(req.request.body.items[0].qty).toBe(6);
    req.flush({ lines: [], totalCents: 0, currency: 'EUR', needsReview: false });
  }));

  it('borne la quantité entre 1 et le maximum', () => {
    start();
    cart.add(item());
    cart.setQty(0, 0);
    expect(cart.items()[0].order.qty).toBe(1);
    cart.setQty(0, 99999);
    expect(cart.items()[0].order.qty).toBe(MAX_QTY);
  });

  it('affiche le message du serveur quand la commande est refusée et garde le panier', fakeAsync(() => {
    start();
    tick(200);
    cart.add(item());
    TestBed.flushEffects();
    tick(200);
    http.expectOne('api/orders/quote').flush({ lines: [], totalCents: 980, currency: 'EUR', needsReview: false });
    cart.email.set('client@exemple.fr');
    cart.checkout();
    http.expectOne('api/orders').flush({ error: 'Référence inconnue.' }, { status: 422, statusText: 'Unprocessable' });
    expect(cart.error()).toBe('Référence inconnue.');
    expect(cart.items().length).toBe(1);
    expect(cart.busy()).toBeFalse();
  }));

  it('exige une adresse e-mail plausible avant d’envoyer la commande, et la transmet nettoyée', fakeAsync(() => {
    start();
    tick(200);
    cart.add(item());
    TestBed.flushEffects();
    tick(200);
    http.expectOne('api/orders/quote').flush({ lines: [], totalCents: 980, currency: 'EUR', needsReview: false });

    for (const bad of ['', 'pas-une-adresse', 'a@b', 'a b@c.fr', 'a@b@c.fr', '<x>@y.fr']) {
      cart.email.set(bad);
      expect(cart.emailValid()).withContext(bad).toBeFalse();
      cart.checkout();
      http.expectNone('api/orders');
      expect(cart.error()).toContain('adresse e-mail valide');
    }

    cart.email.set('  Camille@Exemple.fr ');
    cart.name.set('  Camille Martin  ' + 'x'.repeat(200));
    expect(cart.emailValid()).toBeTrue();
    cart.checkout();
    const order = http.expectOne('api/orders');
    expect(order.request.body.contact.email).toBe('Camille@Exemple.fr');
    expect(order.request.body.contact.name.length).toBe(120);
    expect(order.request.body.items.length).toBe(1);
    expect(cart.error()).toBe('');
    expect(localStorage.getItem('atelier3d.cart.v2')).not.toContain('Exemple');   // jamais stockée dans le navigateur
  }));

  it('vide le panier une fois la commande enregistrée', fakeAsync(() => {
    start();
    tick(200);
    cart.add(item());
    TestBed.flushEffects();
    tick(200);
    http.expectOne('api/orders/quote').flush({ lines: [], totalCents: 980, currency: 'EUR', needsReview: false });
    cart.email.set('client@exemple.fr');
    cart.checkout();
    http.expectOne('api/orders').flush({ id: 'abc', status: 'pending_payment', lines: [], totalCents: 980, currency: 'EUR', needsReview: false });
    TestBed.flushEffects();
    tick(200);
    expect(cart.items()).toEqual([]);
    expect(cart.placed()?.id).toBe('abc');
    expect(localStorage.getItem('atelier3d.cart.v2')).toBe('[]');
  }));
});
