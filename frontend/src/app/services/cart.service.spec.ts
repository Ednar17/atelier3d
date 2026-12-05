import { provideHttpClient, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { TestBed, fakeAsync, tick } from '@angular/core/testing';
import { NEVER, throwError } from 'rxjs';
import { CONFIG, wait } from '../testing';
import { ApiService } from './api.service';
import { CartItem, CartService, MAX_QTY, NAVIGATE, mergeItem, sanitizeItems } from './cart.service';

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
    expect(req.request.body).toEqual({ items: [{ type: 'product', id: 'crochet', color: 'noir', qty: 2 }], delivery: { mode: 'pickup' } });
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

  it('affiche « Serveur injoignable » quand le calcul du prix échoue sans réponse du serveur', fakeAsync(() => {
    start();
    spyOn(TestBed.inject(ApiService), 'quoteOrder').and.returnValue(throwError(() => new Error('réseau coupé')));
    cart.add(item());
    TestBed.flushEffects();
    tick(200);
    expect(cart.error()).toBe('Serveur injoignable. Réessayez dans un instant.');
    expect(cart.quote()).toBeNull();
  }));

  // Un minuteur qui survit à l'application finit par tourner sous l'horloge d'un autre test : en
  // intégration continue, il levait sans fin « executing a cancelled action » (itération 9).
  it('n’interroge plus le serveur une fois l’application détruite : aucun minuteur ne lui survit', async () => {
    start();
    const quote = spyOn(TestBed.inject(ApiService), 'quoteOrder').and.returnValue(NEVER);
    cart.add(item());
    TestBed.flushEffects();                           // le panier demande un prix : debounce en cours
    TestBed.resetTestingModule();                    // l'application est détruite avant la fin du debounce
    await wait(300);
    expect(quote).not.toHaveBeenCalled();
  });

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

  const print = (key: string): CartItem => ({
    key, name: key + '.stl', details: 'PLA',
    order: { type: 'print', qty: 1 } as unknown as CartItem['order'],
  });

  function order(cartService: CartService, token: string | null) {
    cartService.email.set('client@exemple.fr');
    cartService.checkout();
    http.expectOne('api/orders').flush({ id: 'c0de', status: 'pending_payment', lines: [], totalCents: 1, currency: 'EUR', needsReview: true, uploadToken: token });
  }

  it('envoie après la commande le fichier de chaque impression, et signale un échec ou un fichier absent', fakeAsync(() => {
    start();
    const [a, d] = [new File(['solid a'], 'a.stl'), new File(['solid d'], 'd.stl')];
    cart.add(print('a'), a);
    cart.add(print('b'));                                        // page rechargée : fichier perdu
    cart.add(item());
    cart.add(print('d'), d);
    cart.add(print('e'), new File(['e'], 'e.stl'));
    cart.remove(4);
    expect([...cart.files().keys()]).toEqual(['a', 'd']);       // une ligne retirée oublie son fichier
    expect(cart.items().map((i) => cart.missingFile(i))).toEqual([false, true, false, false]);
    TestBed.flushEffects();
    tick(200);
    http.expectOne('api/orders/quote').flush({ lines: [], totalCents: 1, currency: 'EUR', needsReview: true });
    order(cart, 'jeton-secret');
    expect(cart.files().size).toBe(0);
    expect(cart.uploads()).toEqual([
      { name: 'a.stl', state: 'sending' }, { name: 'b.stl', state: 'missing' }, { name: 'd.stl', state: 'sending' }]);

    const first = http.expectOne((r) => r.url === 'api/orders/c0de/files/0');
    expect(first.request.method).toBe('PUT');
    expect(first.request.body).toBe(a);
    expect(first.request.params.get('name')).toBe('a.stl');
    expect(first.request.headers.get('X-Upload-Token')).toBe('jeton-secret');
    expect(first.request.headers.get('Content-Type')).toBe('application/octet-stream');
    http.expectNone((r) => r.url === 'api/orders/c0de/files/3');   // un fichier à la fois
    first.flush(null);
    http.expectOne((r) => r.url === 'api/orders/c0de/files/3').flush({ error: 'Fichier trop volumineux.' }, { status: 413, statusText: 'x' });
    expect(cart.uploads().map((u) => u.state)).toEqual(['sent', 'missing', 'failed']);
    expect(cart.placed()?.id).withContext('la commande reste affichée comme enregistrée').toBe('c0de');
    expect(cart.error()).toBe('');

    cart.add(item());
    expect(cart.uploads()).toEqual([]);
    tick(200);
    http.match(() => true);
  }));

  it('n’envoie rien sans jeton de la part du serveur', fakeAsync(() => {
    start();
    cart.add(print('a'), new File(['a'], 'a.stl'));
    TestBed.flushEffects();
    tick(200);
    http.expectOne('api/orders/quote').flush({ lines: [], totalCents: 1, currency: 'EUR', needsReview: true });
    order(cart, null);
    expect(cart.uploads()).toEqual([{ name: 'a.stl', state: 'missing' }]);
    http.expectNone((r) => r.url.includes('/files/'));
  }));

  it('chiffre l’envoi, exige l’adresse et l’envoie avec la commande, sans la garder', fakeAsync(() => {
    cart = TestBed.inject(CartService);
    http = TestBed.inject(HttpTestingController);
    http.expectOne('api/config').flush(CONFIG);
    TestBed.flushEffects();
    cart.add(item());
    cart.deliveryChoice.set('shipping');
    TestBed.flushEffects();
    tick(200);
    const quote = http.expectOne('api/orders/quote');
    expect(quote.request.body.delivery).toEqual({ mode: 'shipping' });
    quote.flush({ lines: [], totalCents: 1670, currency: 'EUR', needsReview: false });
    cart.email.set('client@exemple.fr');
    cart.checkout();
    http.expectNone('api/orders');
    expect(cart.error()).toContain('adresse de livraison');
    for (const [field, value] of [['name', ' Camille '], ['line1', '12 rue des Lilas'], ['postcode', '75011'], ['city', 'Paris']] as const) {
      expect(cart.addressValid()).toBeFalse();
      cart.setAddress(field, value);
    }
    expect(cart.addressValid()).toBeTrue();
    expect(localStorage.getItem('atelier3d.cart.v2')).not.toContain('Lilas');
    cart.checkout();
    const order = http.expectOne('api/orders');
    expect(order.request.body.delivery).toEqual({ mode: 'shipping', address: { name: 'Camille', line1: '12 rue des Lilas', line2: '', postcode: '75011', city: 'Paris', country: 'FR' } });
    order.flush({ id: 'c0de', status: 'pending_payment', trackingToken: 'jeton', lines: [], totalCents: 1670, currency: 'EUR', needsReview: false });
    expect(cart.address().line1).toBe('');                    // oubliée une fois la commande passée
    tick(200);
    http.match(() => true);
  }));

  it('suit le mode proposé par l’atelier', () => {
    cart = TestBed.inject(CartService);
    http = TestBed.inject(HttpTestingController);
    expect(cart.delivery()).toBe('pickup');                    // catalogue pas encore reçu
    http.expectOne('api/config').flush({ ...CONFIG, sale: { ...CONFIG.sale, pickup: false } });
    expect(cart.delivery()).toBe('shipping');
    cart.deliveryChoice.set('shipping');
    expect(cart.delivery()).toBe('shipping');
  });

  it('suit le mode proposé par l’atelier quand l’envoi n’est pas proposé', () => {
    cart = TestBed.inject(CartService);
    http = TestBed.inject(HttpTestingController);
    http.expectOne('api/config').flush({ ...CONFIG, sale: { ...CONFIG.sale, shipping: false } });
    cart.deliveryChoice.set('shipping');
    expect(cart.delivery()).toBe('pickup');
  });

  it('ouvre la page de paiement dans l’onglet', () => {
    const real = NAVIGATE.target;
    const fake = { assign: jasmine.createSpy('assign') };
    NAVIGATE.target = fake;
    NAVIGATE.to('https://paiement.example/z');
    NAVIGATE.target = real;
    expect(fake.assign).toHaveBeenCalledWith('https://paiement.example/z');
    expect(real).toBe(location);
  });

  it('part payer chez le prestataire, ou explique l’échec', () => {
    start();
    const go = spyOn(NAVIGATE, 'to');
    cart.pay();                                                  // pas de commande : rien
    http.expectNone((r) => r.url.endsWith('/pay'));
    cart.placed.set({ id: 'c0de', status: 'pending_payment', trackingToken: 'jeton' } as never);
    cart.pay();
    cart.pay();                                                  // déjà en cours : ignoré
    const pay = http.expectOne('api/orders/c0de/pay');
    expect(pay.request.body).toEqual({ token: 'jeton' });
    pay.flush({ url: 'https://checkout.example/session' });
    expect(go).toHaveBeenCalledWith('https://checkout.example/session');
    cart.paying.set(false);
    cart.pay();
    http.expectOne('api/orders/c0de/pay').flush({ error: 'Paiement momentanément indisponible.' }, { status: 502, statusText: 'x' });
    expect(cart.paying()).toBeFalse();
    expect(cart.error()).toBe('Paiement momentanément indisponible.');
  });
});
