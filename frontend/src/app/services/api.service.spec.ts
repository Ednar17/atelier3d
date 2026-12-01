import { HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ADMIN_STATE, CONFIG, ESTIMATE, httpTesting } from '../testing';
import { AdminService } from './admin.service';
import { ApiService } from './api.service';
import { CartService } from './cart.service';

describe('ApiService', () => {
  let api: ApiService;
  let http: HttpTestingController;

  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: httpTesting() });
    api = TestBed.inject(ApiService);
    http = TestBed.inject(HttpTestingController);
  });

  it('charge le catalogue une fois au démarrage, en laissant jouer le cache du navigateur', () => {
    const request = http.expectOne('api/config');
    expect(request.request.method).toBe('GET');
    request.flush(CONFIG);
    expect(api.config()?.products.length).toBe(3);
    expect(api.configError()).toBeFalse();
  });

  it('signale un catalogue indisponible puis se rétablit au rechargement', () => {
    http.expectOne('api/config').flush('panne', { status: 503, statusText: 'Indisponible' });
    expect(api.configError()).toBeTrue();
    api.refresh();
    http.expectOne('api/config').flush(CONFIG);
    expect(api.configError()).toBeFalse();
    expect(api.config()).toEqual(CONFIG);
  });

  it('après une modification, change l’adresse demandée pour contourner le cache de tout navigateur', () => {
    http.expectOne('api/config').flush(CONFIG);
    api.refresh(true);
    const forced = http.expectOne((r) => r.url.startsWith('api/config?v='));
    expect(forced.request.url).toMatch(/^api\/config\?v=\d+$/);
    forced.flush({ ...CONFIG, products: [] });
    expect(api.config()?.products).toEqual([]);
    api.refresh();                                   // les chargements suivants gardent cette version
    expect(http.expectOne((r) => r.url.startsWith('api/config')).request.url).toBe(forced.request.url);
  });

  it('ignore une version mémorisée invalide et fonctionne sans stockage', () => {
    http.expectOne('api/config').flush(CONFIG);
    localStorage.setItem('atelier3d.catalogue.v', '<script>');
    api.refresh();
    expect(http.expectOne((r) => r.url.startsWith('api/config')).request.url).toBe('api/config');
    localStorage.removeItem('atelier3d.catalogue.v');
    spyOn(Storage.prototype, 'getItem').and.throwError('stockage bloqué');
    spyOn(Storage.prototype, 'setItem').and.throwError('stockage bloqué');
    api.refresh(true);
    expect(http.expectOne((r) => r.url.startsWith('api/config')).request.url).toBe('api/config');
  });

  it('n’envoie que des mesures et des références, jamais de prix', () => {
    http.expectOne('api/config').flush(CONFIG);
    const body = { geometry: { volume: 1, area: 1, height: 1, supportVolume: 0 }, options: { material: 'pla', quality: 'standard', color: 'noir', infill: 0.2, withSupports: true }, qty: 1 };
    api.quotePrint(body).subscribe((e) => expect(e).toEqual(ESTIMATE));
    const quote = http.expectOne('api/quotes/print');
    expect(quote.request.method).toBe('POST');
    expect(quote.request.body).toEqual(body);
    quote.flush(ESTIMATE);

    const items = [{ type: 'product' as const, id: 'crochet', color: 'noir', qty: 2 }];
    api.quoteOrder(items, 'shipping').subscribe();
    expect(http.expectOne('api/orders/quote').request.body).toEqual({ items, delivery: { mode: 'shipping' } });
    const contact = { email: 'client@exemple.fr', name: 'Camille' };
    api.createOrder(items, contact, { mode: 'pickup' }).subscribe();
    const order = http.expectOne('api/orders');
    expect(order.request.body).toEqual({ items, contact, delivery: { mode: 'pickup' } });
    expect(JSON.stringify(order.request.body)).not.toMatch(/cents|price/i);

    api.pay('abc', 'jeton').subscribe();
    const pay = http.expectOne('api/orders/abc/pay');
    expect(pay.request.body).toEqual({ token: 'jeton' });                   // aucun montant : le serveur le connaît
    api.trackPay('jeton').subscribe();
    expect(http.expectOne('api/track/jeton/pay').request.method).toBe('POST');
    api.page('cgv').subscribe();
    expect(http.expectOne('api/pages/cgv').request.method).toBe('GET');
    api.invoice('jeton').subscribe();
    expect(http.expectOne('api/invoice/jeton').request.method).toBe('GET');
  });
});

describe('AdminService', () => {
  let admin: AdminService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: httpTesting() });
    admin = TestBed.inject(AdminService);
    http = TestBed.inject(HttpTestingController);
  });

  it('appelle les bonnes routes avec les bonnes méthodes', () => {
    admin.session().subscribe();
    expect(http.expectOne('api/admin/session').request.method).toBe('GET');
    admin.login('admin', 'secret-de-test').subscribe();
    const login = http.expectOne('api/admin/login');
    expect(login.request.method).toBe('POST');
    expect(login.request.body).toEqual({ username: 'admin', password: 'secret-de-test' });
    admin.saveAccount({ currentPassword: 'secret-de-test', username: 'camille', newPassword: 'un-nouveau-secret' }).subscribe();
    const account = http.expectOne('api/admin/account');
    expect(account.request.method).toBe('PUT');
    expect(account.request.body).toEqual({ currentPassword: 'secret-de-test', username: 'camille', newPassword: 'un-nouveau-secret' });
    admin.logout().subscribe();
    expect(http.expectOne('api/admin/logout').request.method).toBe('POST');
    admin.state().subscribe((s) => expect(s).toEqual(ADMIN_STATE));
    http.expectOne('api/admin/state').flush(ADMIN_STATE);
    admin.orders().subscribe();
    expect(http.expectOne('api/admin/orders').request.method).toBe('GET');
    admin.checklist().subscribe();
    expect(http.expectOne('api/admin/checklist').request.method).toBe('GET');
    admin.saveContent(ADMIN_STATE.content).subscribe();
    expect(http.expectOne('api/admin/content').request.method).toBe('PUT');
    admin.savePhoto({ id: 3, url: 'medias/x.png', alt: 'Vase', caption: '', material: '', position: 2 }).subscribe();
    expect(http.expectOne('api/admin/gallery/3').request.body).toEqual({ alt: 'Vase', caption: '', material: '', position: 2 });
    admin.removePhoto(3).subscribe();
    expect(http.expectOne('api/admin/gallery/3').request.method).toBe('DELETE');
    admin.saveShop(ADMIN_STATE.shop).subscribe();
    const shop = http.expectOne('api/admin/shop');
    expect(shop.request.method).toBe('PUT');
    expect(shop.request.body.shippingTiers).toEqual([{ maxGrams: 1000, priceCents: 690 }, { maxGrams: 3000, priceCents: 990 }]);
    expect(Object.keys(shop.request.body)).not.toContain('invoiceNext');      // compteur jamais envoyé
    expect(Object.keys(shop.request.body)).not.toContain('paymentEnabled');
    admin.savePricing(ADMIN_STATE.pricing).subscribe();
    const pricing = http.expectOne('api/admin/pricing');
    expect(pricing.request.method).toBe('PUT');
    expect(pricing.request.body).toEqual(ADMIN_STATE.pricing);
  });

  it('protège l’identifiant placé dans l’adresse', () => {
    admin.save('products', 'a/b ?c', { name: 'x' }).subscribe();
    const save = http.expectOne('api/admin/products/a%2Fb%20%3Fc');
    expect(save.request.method).toBe('PUT');
    expect(save.request.body).toEqual({ name: 'x' });
    admin.remove('colors', 'noir').subscribe();
    expect(http.expectOne('api/admin/colors/noir').request.method).toBe('DELETE');
  });
});

describe('CartService — cas limites', () => {
  const item = { key: 'product:crochet:noir', name: 'Crochet mural', details: 'Noir', order: { type: 'product' as const, id: 'crochet', color: 'noir', qty: 2 } };

  function start(): { cart: CartService; http: HttpTestingController } {
    TestBed.resetTestingModule();                    // repart toujours d'un module neuf
    TestBed.configureTestingModule({ providers: httpTesting() });
    const cart = TestBed.inject(CartService);
    const http = TestBed.inject(HttpTestingController);
    http.match('api/config').forEach((r) => r.flush(CONFIG));
    TestBed.flushEffects();
    return { cart, http };
  }

  beforeEach(() => localStorage.clear());

  it('repart d’un panier vide si le stockage du navigateur est corrompu', () => {
    localStorage.setItem('atelier3d.cart.v2', '{ceci n’est pas du JSON');
    expect(start().cart.items()).toEqual([]);
  });

  it('retrouve le panier enregistré lors d’une visite précédente', () => {
    localStorage.setItem('atelier3d.cart.v2', JSON.stringify([item]));
    const { cart } = start();
    expect(cart.items().length).toBe(1);
    expect(cart.count()).toBe(2);
  });

  it('retire une ligne et efface le message d’erreur', () => {
    const { cart } = start();
    cart.add(item);
    cart.add({ ...item, key: 'autre' });
    cart.error.set('ancienne erreur');
    cart.remove(0);
    expect(cart.items().map((i) => i.key)).toEqual(['autre']);
    expect(cart.error()).toBe('');
  });

  it('se resynchronise quand le panier change dans un autre onglet', () => {
    const { cart } = start();
    localStorage.setItem('atelier3d.cart.v2', JSON.stringify([item]));
    window.dispatchEvent(new StorageEvent('storage', { key: 'autre-cle' }));
    expect(cart.items()).toEqual([]);
    window.dispatchEvent(new StorageEvent('storage', { key: 'atelier3d.cart.v2' }));
    expect(cart.items().length).toBe(1);
  });

  it('continue de fonctionner en mémoire si le stockage est indisponible', () => {
    const { cart } = start();
    spyOn(Storage.prototype, 'setItem').and.throwError('quota dépassé');
    cart.add(item);
    expect(() => TestBed.flushEffects()).not.toThrow();
    expect(cart.count()).toBe(2);
  });

  it('ne lance pas deux commandes à la fois et ignore un panier vide', () => {
    const { cart, http } = start();
    cart.email.set('client@exemple.fr');
    cart.checkout();
    http.expectNone('api/orders');
    cart.add(item);
    cart.checkout();
    cart.checkout();
    expect(http.match('api/orders').length).toBe(1);
  });

  it('distingue serveur injoignable et refus sans message', () => {
    const { cart, http } = start();
    cart.email.set('client@exemple.fr');
    cart.add(item);
    cart.checkout();
    http.expectOne('api/orders').error(new ProgressEvent('error'));
    expect(cart.error()).toBe('Serveur injoignable. Réessayez dans un instant.');
    cart.checkout();
    http.expectOne('api/orders').flush(null, { status: 500, statusText: 'Erreur' });
    expect(cart.error()).toBe('Commande refusée.');
  });
});

describe('panier — nettoyage des données enregistrées', () => {
  it('remplace des détails absents ou non textuels par un texte vide, et les tronque', async () => {
    const { sanitizeItems } = await import('./cart.service');
    const order = { type: 'product', id: 'crochet', color: 'noir', qty: 1 };
    const out = sanitizeItems([
      { key: 'a', name: 'A', details: 42, order },
      { key: 'b', name: 'B', order },
      { key: 'c', name: 'C', details: 'x'.repeat(500), order },
      { key: 'x'.repeat(601), name: 'Trop long', details: '', order },
      { key: 'd', name: 'x'.repeat(256), details: '', order },
      { key: 'e', name: 'Sans commande', details: '' },
    ]);
    expect(out.map((i) => i.details.length)).toEqual([0, 0, 300]);
  });
});
