import { HttpTestingController } from '@angular/common/http/testing';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { Router, provideRouter, withComponentInputBinding } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import * as THREE from 'three';
import { AppComponent } from '../app.component';
import { appConfig } from '../app.config';
import { routes } from '../app.routes';
import { CartDrawerComponent } from '../components/cart-drawer.component';
import { ApiService } from '../services/api.service';
import { CartService } from '../services/cart.service';
import { ADMIN_STATE, CONFIG, ESTIMATE, flushConfig, httpTesting, stlCube, wait } from '../testing';
import { AppConfig } from '../core/models';
import { AdminComponent } from './admin.component';
import { BoutiqueComponent } from './boutique.component';
import { HomeComponent } from './home.component';
import { SuiviComponent } from './suivi.component';
import { FactureComponent, PRINTER } from './facture.component';
import { NAVIGATE } from '../services/cart.service';
import { LegalComponent } from './legal.component';
import { SeoService, structuredData } from '../services/seo.service';

const QUOTE = { lines: [{ type: 'product', name: 'Crochet mural', details: 'Noir', qty: 2, unitCents: 490, feeCents: 0, totalCents: 980, verified: true }], itemsCents: 980, deliveryMode: 'pickup', shippingCents: 0, weightGrams: 200, totalCents: 980,
  vat: { mode: 'franchise', rate: 0, htCents: 980, vatCents: 0, ttcCents: 980, mention: 'TVA non applicable, art. 293 B du CGI' }, leadDays: 3,
  currency: 'EUR', needsReview: false };
const STATUSES = [
  { code: 'pending_payment', label: 'En attente de paiement' }, { code: 'paid', label: 'Payée' },
  { code: 'printing', label: 'En impression' }, { code: 'shipped', label: 'Expédiée' },
  { code: 'ready', label: 'Prête à retirer' }, { code: 'done', label: 'Terminée' }, { code: 'cancelled', label: 'Annulée' },
];
const META = { mailEnabled: true, statuses: STATUSES };
const FOLLOW = { note: '', trackingNumber: '', trackingToken: 'jeton-de-suivi-000000000000000', events: [], next: [] as string[] };
const ITEM = { key: 'product:crochet:noir', name: 'Crochet mural', details: 'Noir', order: { type: 'product' as const, id: 'crochet', color: 'noir', qty: 2 } };

function setup<T>(component: new (...args: never[]) => T): { fixture: ComponentFixture<T>; http: HttpTestingController; cart: CartService } {
  localStorage.clear();
  TestBed.resetTestingModule();                      // repart toujours d'un module neuf
  TestBed.configureTestingModule({ providers: [...httpTesting(), provideRouter(routes)] });
  const fixture = TestBed.createComponent(component as never) as ComponentFixture<T>;
  const http = TestBed.inject(HttpTestingController);
  return { fixture, http, cart: TestBed.inject(CartService) };
}

const text = (fixture: ComponentFixture<unknown>, selector: string): string =>
  (fixture.nativeElement as HTMLElement).querySelector(selector)?.textContent?.trim() ?? '';
const all = (fixture: ComponentFixture<unknown>, selector: string): HTMLElement[] =>
  Array.from((fixture.nativeElement as HTMLElement).querySelectorAll<HTMLElement>(selector));

// ── Application ────────────────────────────────────────────────────────────
describe('application', () => {
  it('affiche l’en-tête, ouvre le panier et compte les articles', () => {
    const { fixture, http, cart } = setup(AppComponent);
    flushConfig(http);
    fixture.detectChanges();
    expect(all(fixture, '.site-header nav a').map((a) => a.textContent?.trim())).toEqual(['Devis sur mesure', 'Boutique']);
    expect(all(fixture, '#cart-count').length).toBe(0);
    cart.add(ITEM);
    cart.open.set(false);
    fixture.detectChanges();
    expect(text(fixture, '#cart-count')).toBe('2');
    (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('#cart-btn')!.click();
    expect(cart.open()).toBeTrue();
  });

  it('déclare ses fournisseurs et charge chaque page à la demande', async () => {
    expect(appConfig.providers.length).toBeGreaterThan(3);
    TestBed.configureTestingModule({ providers: [...httpTesting(), provideRouter(routes)] });
    const harness = await RouterTestingHarness.create();
    expect(await harness.navigateByUrl('/boutique')).toBeInstanceOf(BoutiqueComponent);
    expect(await harness.navigateByUrl('/admin')).toBeInstanceOf(AdminComponent);
    await harness.navigateByUrl('/adresse-inconnue');
    expect(TestBed.inject(Router).url).toBe('/');
    TestBed.inject(HttpTestingController).match(() => true);
  });
});

// ── Panier ─────────────────────────────────────────────────────────────────
describe('panneau du panier', () => {
  it('affiche « … » tant que le serveur n’a pas chiffré, puis ses montants', async () => {
    const { fixture, http, cart } = setup(CartDrawerComponent);
    flushConfig(http);
    fixture.detectChanges();
    expect(text(fixture, '.cart-items')).toContain('Votre panier est vide.');
    expect(text(fixture, '.cart-total')).toContain('0,00');

    cart.add(ITEM);
    fixture.detectChanges();
    expect(text(fixture, '.line-total')).toBe('…');
    expect(text(fixture, '.cart-total')).toBe('…');
    expect((fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.checkout')!.disabled).toBeTrue();

    await wait(450);
    http.expectOne('api/orders/quote').flush(QUOTE);
    fixture.detectChanges();
    expect(text(fixture, '.line-total')).toContain('9,80');
    expect(text(fixture, '.cart-item .tag')).toBe('Boutique');
  });

  it('modifie les quantités, retire une ligne et se ferme', async () => {
    const { fixture, http, cart } = setup(CartDrawerComponent);
    flushConfig(http);
    cart.add(ITEM);
    cart.add({ ...ITEM, key: 'print:x', order: { type: 'print', name: 'x.stl', qty: 1, geometry: { volume: 1, area: 1, height: 1, supportVolume: 0 }, options: { material: 'pla', quality: 'standard', color: 'noir', infill: 0.2, withSupports: false } } });
    fixture.detectChanges();
    expect(all(fixture, '.cart-item .tag').map((t) => t.textContent)).toEqual(['Boutique', 'Sur mesure']);
    const buttons = all(fixture, '.cart-item:first-child button');
    buttons[1].click();                              // +
    expect(cart.items()[0].order.qty).toBe(3);
    fixture.detectChanges();
    buttons[0].click();                              // −
    expect(cart.items()[0].order.qty).toBe(2);
    buttons[2].click();                              // Retirer
    expect(cart.items().length).toBe(1);

    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    expect(cart.open()).toBeFalse();
    cart.open.set(true);
    (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('.cart-backdrop')!.click();
    expect(cart.open()).toBeFalse();
    cart.open.set(true);
    (fixture.nativeElement as HTMLElement).querySelector<HTMLElement>('.close')!.click();
    expect(cart.open()).toBeFalse();
    await wait(450);
    http.match(() => true);
  });

  it('confirme la commande avec le total du serveur, ou affiche son refus', async () => {
    const { fixture, http, cart } = setup(CartDrawerComponent);
    flushConfig(http);
    cart.add(ITEM);
    await wait(450);
    http.expectOne('api/orders/quote').flush(QUOTE);
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    const checkout = el.querySelector<HTMLButtonElement>('.checkout')!;
    expect(checkout.disabled).withContext('sans e-mail').toBeTrue();
    const type = (selector: string, value: string): void => {
      const field = el.querySelector<HTMLInputElement>(selector)!;
      field.value = value;
      field.dispatchEvent(new Event('input'));
      fixture.detectChanges();
    };
    type('#order-email', 'pas-une-adresse');
    expect(checkout.disabled).withContext('e-mail invalide').toBeTrue();
    type('#order-email', 'camille@exemple.fr');
    type('#order-name', 'Camille Martin');
    expect(checkout.disabled).toBeFalse();
    expect(text(fixture, '.contact-note')).toContain('uniquement à vous recontacter');
    checkout.click();
    const sent = http.expectOne('api/orders');
    expect(sent.request.body.contact).toEqual({ email: 'camille@exemple.fr', name: 'Camille Martin' });
    sent.flush({ error: 'Référence inconnue.' }, { status: 422, statusText: 'Refus' });
    fixture.detectChanges();
    expect(text(fixture, '.cart-msg.bad')).toBe('Référence inconnue.');

    cart.checkout();
    http.expectOne('api/orders').flush({ ...QUOTE, id: 'abcdef12-0000', status: 'pending_payment', needsReview: true, trackingToken: 'jeton-de-suivi' });
    fixture.detectChanges();
    expect(text(fixture, '.order-id')).toBe('ABCDEF12');
    expect(text(fixture, '.order-total')).toContain('9,80');
    expect(text(fixture, '.cart-msg.ok')).toContain('contrôlées à réception');
    const link = el.querySelector<HTMLAnchorElement>('.tracking-link')!;
    expect(link.getAttribute('href')).toBe('/suivi/jeton-de-suivi');
    cart.open.set(true);
    link.click();
    expect(cart.open()).withContext('le panier se ferme en suivant le lien').toBeFalse();
    expect(el.querySelector('#order-email')).withContext('panier vidé : plus de formulaire').toBeNull();
  });

  it('dit au client où en est l’envoi de ses fichiers, et lequel manque', async () => {
    const { fixture, http, cart } = setup(CartDrawerComponent);
    flushConfig(http);
    const print = { key: 'print:a', name: 'potence.stl', details: 'PLA', order: { type: 'print' as const, qty: 1 } as unknown as typeof ITEM.order };
    cart.add(print);                                                       // comme après un rechargement : pas de fichier
    fixture.detectChanges();
    expect(text(fixture, '.cart-item .file-missing')).toContain('Fichier non joint');
    cart.add({ ...print, key: 'print:b' }, new File(['x'], 'b.stl'));
    fixture.detectChanges();
    expect(all(fixture, '.cart-item .file-missing').length).toBe(1);
    await wait(450);
    http.match(() => true);

    cart.placed.set({ ...QUOTE, id: 'abcdef12-0000', status: 'pending_payment', trackingToken: 'jeton' } as never);
    cart.uploads.set([
      { name: 'a.stl', state: 'sending' }, { name: 'b.stl', state: 'sent' },
      { name: 'c.stl', state: 'failed' }, { name: 'd.stl', state: 'missing' },
    ]);
    fixture.detectChanges();
    const states = all(fixture, '.uploads li').map((li) => li.textContent!.trim());
    expect(states[0]).toContain('Envoi de « a.stl »');
    expect(states[1]).toContain('« b.stl » envoyé à l’atelier');
    expect(states[2]).toContain('n’a pas pu être envoyé. Votre commande est bien enregistrée');
    expect(states[3]).toContain('« d.stl » non joint');
  });
});

// ── Boutique ───────────────────────────────────────────────────────────────
describe('boutique', () => {
  it('liste les produits, filtre par catégorie et ajoute au panier dans la couleur choisie', () => {
    const { fixture, http, cart } = setup(BoutiqueComponent);
    fixture.detectChanges();
    expect(all(fixture, '.product').length).toBe(0);            // catalogue pas encore arrivé
    expect(fixture.componentInstance.colors()).toEqual([]);
    flushConfig(http);
    fixture.detectChanges();
    expect(all(fixture, '.product').length).toBe(3);
    expect(all(fixture, '#filters .chip').map((c) => c.textContent?.trim())).toEqual(['Tout', 'Maison', 'Atelier', 'Déco']);
    expect(all(fixture, '.thumb svg > *').length).toBeGreaterThan(3);   // pictogrammes dessinés

    all(fixture, '#filters .chip')[2].click();
    fixture.detectChanges();
    expect(all(fixture, '.product h3').map((h) => h.textContent)).toEqual(['Boîte']);

    const select = (fixture.nativeElement as HTMLElement).querySelector<HTMLSelectElement>('.product select')!;
    expect(select.value).toBe('blanc');                          // couleur de vitrine du 2ᵉ produit
    select.value = 'noir';
    select.dispatchEvent(new Event('change'));
    fixture.detectChanges();
    (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.product .add')!.click();
    expect(cart.items()[0]).toEqual({ key: 'product:boite:noir', name: 'Boîte', details: 'Noir', order: { type: 'product', id: 'boite', color: 'noir', qty: 1 } });
  });

  it('prévient quand le catalogue est indisponible', () => {
    const { fixture, http } = setup(BoutiqueComponent);
    http.expectOne('api/config').flush('x', { status: 500, statusText: 'Panne' });
    fixture.detectChanges();
    expect(text(fixture, '.error')).toContain('momentanément indisponible');
  });

  it('retombe sur la première couleur si la couleur de vitrine n’existe plus', () => {
    const { fixture, http } = setup(BoutiqueComponent);
    flushConfig(http, { ...CONFIG, colors: [{ id: 'violet', name: 'Violet', hex: '#8a2be2' }] });
    fixture.detectChanges();
    expect(fixture.componentInstance.colorOf(CONFIG.products[0]).id).toBe('violet');
  });
});

// ── Administration ─────────────────────────────────────────────────────────
describe('écran d’administration', () => {
  const ACCOUNT = { authenticated: true, username: 'admin', provisional: false };
  function open(session: 'ok' | 'provisoire' | 401 | 404 = 'ok') {
    const context = setup(AdminComponent);
    flushConfig(context.http);
    const request = context.http.expectOne('api/admin/session');
    if (session === 'ok' || session === 'provisoire') {
      request.flush({ ...ACCOUNT, provisional: session === 'provisoire' });
      context.http.expectOne('api/admin/state').flush(structuredClone(ADMIN_STATE));
    } else {
      request.flush({ error: 'x' }, { status: session, statusText: 'x' });
    }
    context.fixture.detectChanges();
    current = context.fixture;
    return { ...context, c: context.fixture.componentInstance, el: context.fixture.nativeElement as HTMLElement };
  }
  let current: ComponentFixture<AdminComponent>;
  /** Saisit une valeur comme le ferait le gérant, puis laisse l'écran se mettre à jour. */
  const input = (el: HTMLElement, selector: string, value: string | boolean): void => {
    const field = el.querySelector<HTMLInputElement>(selector)!;
    if (typeof value === 'boolean') field.checked = value; else field.value = value;
    field.dispatchEvent(new Event('change'));
    current.detectChanges();
  };

  it('indique que l’administration n’est pas activée quand aucun mot de passe n’est configuré', () => {
    const { fixture } = open(404);
    expect(text(fixture, '#admin-unavailable')).toContain('n’est pas activée');
    expect(all(fixture, '#admin-password').length).toBe(0);
  });

  it('demande identifiant et mot de passe, refuse les mauvais, vide le mot de passe, puis ouvre les réglages', () => {
    const { fixture, http, c, el } = open(401);
    expect(all(fixture, '.admin-tabs').length).toBe(0);
    const username = el.querySelector<HTMLInputElement>('#admin-username')!;
    const password = el.querySelector<HTMLInputElement>('#admin-password')!;
    const form = el.querySelector<HTMLFormElement>('form')!;
    const submit = () => form.dispatchEvent(new Event('submit', { cancelable: true }));

    submit();                                        // champs vides : rien ne part
    password.value = 'sans-identifiant';
    submit();
    username.value = '   ';
    submit();
    username.value = 'admin';
    password.value = '';
    submit();
    http.expectNone('api/admin/login');

    password.value = 'mauvais';
    submit();
    submit();                                        // double clic : une seule requête
    const refused = http.expectOne('api/admin/login');
    expect(refused.request.body).toEqual({ username: 'admin', password: 'mauvais' });
    refused.flush({ error: 'Identifiant ou mot de passe incorrect.' }, { status: 401, statusText: 'x' });
    fixture.detectChanges();
    expect(text(fixture, '#admin-message')).toBe('Identifiant ou mot de passe incorrect.');
    expect(password.value).toBe('');
    expect(username.value).toBe('admin');            // l'identifiant, lui, reste saisi

    password.value = 'encore-faux';
    submit();
    http.expectOne('api/admin/login').flush({ error: 'Trop' }, { status: 429, statusText: 'x' });
    expect(c.message()?.text).toContain('Trop de tentatives');

    username.value = '  admin  ';
    password.value = 'le-bon-mot-de-passe';
    submit();
    const accepted = http.expectOne('api/admin/login');
    expect(accepted.request.body.username).toBe('admin');
    accepted.flush(null);
    http.expectOne('api/admin/session').flush({ ...ACCOUNT, provisional: true });
    http.expectOne('api/admin/state').flush(structuredClone(ADMIN_STATE));
    fixture.detectChanges();
    expect(password.value).toBe('');
    expect(all(fixture, '#admin-pricing').length).toBe(1);
    expect(c.message()).toBeNull();
    expect(text(fixture, '#admin-provisional')).toContain('identifiants de départ');
  });

  it('signale une session illisible juste après la connexion', () => {
    const { http, c, el } = open(401);
    el.querySelector<HTMLInputElement>('#admin-username')!.value = 'admin';
    el.querySelector<HTMLInputElement>('#admin-password')!.value = 'le-bon-mot-de-passe';
    el.querySelector<HTMLFormElement>('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
    http.expectOne('api/admin/login').flush(null);
    http.expectOne('api/admin/session').error(new ProgressEvent('error'));
    expect(c.message()?.text).toContain('Serveur injoignable');
    expect(c.authenticated()).toBeFalse();
  });

  it('invite à remplacer les identifiants de départ, et les change depuis l’onglet Compte', () => {
    const { fixture, http, c, el } = open('provisoire');
    expect(text(fixture, '#admin-provisional')).toContain('identifiants de départ');
    el.querySelector<HTMLButtonElement>('#admin-provisional button')!.click();
    fixture.detectChanges();
    expect(c.tab()).toBe('account');
    const field = (id: string) => el.querySelector<HTMLInputElement>(id)!;
    expect(field('#acc-username').value).toBe('admin');
    expect(text(fixture, 'label[for="acc-new"]')).not.toContain('laissez vide');
    const submit = () => {
      el.querySelector<HTMLFormElement>('form.admin-account')!.dispatchEvent(new Event('submit', { cancelable: true }));
      fixture.detectChanges();
    };

    submit();
    expect(c.message()).toEqual({ text: 'Saisissez votre mot de passe actuel pour confirmer.', error: true });
    field('#acc-current').value = 'mot-de-passe-de-depart';
    field('#acc-username').value = 'ab';
    submit();
    expect(c.message()?.text).toBe('L’identifiant doit faire au moins 3 caractères.');
    field('#acc-username').value = ' camille ';
    field('#acc-new').value = 'court';
    submit();
    expect(c.message()?.text).toBe('Le nouveau mot de passe doit faire au moins 12 caractères.');
    field('#acc-new').value = 'un-nouveau-mot-de-passe';
    field('#acc-confirm').value = 'un-autre-mot-de-passe';
    submit();
    expect(c.message()?.text).toBe('Les deux saisies du nouveau mot de passe diffèrent.');
    http.expectNone('api/admin/account');

    field('#acc-confirm').value = 'un-nouveau-mot-de-passe';
    submit();
    const change = http.expectOne('api/admin/account');
    expect(change.request.body).toEqual({ currentPassword: 'mot-de-passe-de-depart', username: 'camille', newPassword: 'un-nouveau-mot-de-passe' });
    change.flush({ authenticated: true, username: 'camille', provisional: false });
    http.match(() => true);
    fixture.detectChanges();
    expect(text(fixture, '#admin-message')).toContain('Identifiants enregistrés');
    expect(all(fixture, '#admin-provisional').length).toBe(0);
    expect([field('#acc-new').value, field('#acc-confirm').value, field('#acc-current').value]).toEqual(['', '', '']);
    expect(field('#acc-username').value).toBe('camille');
    expect(text(fixture, 'label[for="acc-new"]')).toContain('laissez vide');
  });

  it('change le seul identifiant, et vide les mots de passe même si le serveur refuse', () => {
    const { fixture, http, c, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="account"]')!.click();
    fixture.detectChanges();
    const field = (id: string) => el.querySelector<HTMLInputElement>(id)!;
    const submit = () => el.querySelector<HTMLFormElement>('form.admin-account')!.dispatchEvent(new Event('submit', { cancelable: true }));
    field('#acc-username').value = 'camille.martin';
    field('#acc-current').value = 'pas-le-bon';
    submit();
    const change = http.expectOne('api/admin/account');
    expect(change.request.body).toEqual({ currentPassword: 'pas-le-bon', username: 'camille.martin' });   // pas de nouveau mot de passe
    change.flush({ error: 'Mot de passe actuel incorrect.' }, { status: 403, statusText: 'x' });
    expect(c.message()).toEqual({ text: 'Mot de passe actuel incorrect.', error: true });
    expect(field('#acc-current').value).toBe('');
    expect(c.account()?.username).toBe('admin');
    expect(c.authenticated()).toBeTrue();
  });

  it('modifie les tarifs en euros et en pourcentages, et envoie des centimes et des taux', () => {
    const { fixture, http, c, el } = open();
    expect(el.querySelector<HTMLInputElement>('#p-machine')!.value).toBe('2.50');
    expect(el.querySelector<HTMLInputElement>('#p-waste')!.value).toBe('8');

    input(el, '#p-machine', '3.20');
    input(el, '#p-setup', '');                       // champ vidé : valeur conservée, jamais 0
    input(el, '#p-waste', '12.5');
    c.setWaste('abc');
    c.setPrice('minUnitCents', '5,00');             // la virgule est comprise
    input(el, '.tier-qty', '4');
    input(el, '.tier-rate', '7');
    c.setTier(0, 'rate', 'abc');
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('#add-tier')!.click();
    fixture.detectChanges();
    expect(all(fixture, '#tiers tbody tr').length).toBe(3);
    all(fixture, '.tier-remove')[1].click();
    fixture.detectChanges();

    el.querySelector<HTMLButtonElement>('#save-pricing')!.click();
    c.savePricing();                                 // déjà en cours : ignoré
    const save = http.expectOne('api/admin/pricing');
    expect(save.request.body).toEqual({
      machineHourlyCents: 320, setupFeeCents: 300, supportRemovalFeeCents: 150, minUnitCents: 500, wasteFactor: 1.125,
      discounts: [{ minQty: 4, rate: 0.07 }, { minQty: 15, rate: 0.05 }],
    });
    save.flush({ ...save.request.body, discounts: [] });
    fixture.detectChanges();
    expect(text(fixture, '#admin-message')).toContain('Tarifs enregistrés');
    expect(text(fixture, '#tiers')).toContain('Aucune remise.');
    expect(http.expectOne((r) => r.url.startsWith('api/config')).request.url).toMatch(/\?v=\d+$/);   // le site se met à jour, quel que soit le navigateur
  });

  it('règle la machine et le calage de la durée, et envoie les valeurs au serveur', () => {
    const { fixture, http, c, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="printer"]')!.click();
    fixture.detectChanges();
    expect(el.querySelector<HTMLInputElement>('#m-bed-z')!.value).toBe('256');
    expect(el.querySelector<HTMLInputElement>('#m-time')!.value).toBe('1');
    expect(text(fixture, '#admin-printer')).toContain('mettez 1,2');

    input(el, '#m-time', '1.2');
    c.setPrinter('lineWidth', '0,45');              // la virgule est comprise
    input(el, '#m-bed-z', '');                      // champ vidé : valeur conservée, jamais 0
    input(el, '#m-walls', '4');
    c.setPrinter('avgSpeed', 'abc');
    fixture.detectChanges();

    el.querySelector<HTMLButtonElement>('#save-printer')!.click();
    c.savePrinter();                                 // déjà en cours : ignoré
    const save = http.expectOne('api/admin/printer');
    expect(save.request.body).toEqual({ ...ADMIN_STATE.printer, timeFactor: 1.2, walls: 4, lineWidth: 0.45 });
    save.flush({ ...save.request.body, bedZ: 300 });
    fixture.detectChanges();
    expect(text(fixture, '#admin-message')).toContain('Réglages de la machine enregistrés');
    expect(el.querySelector<HTMLInputElement>('#m-bed-z')!.value).toBe('300');   // la réponse du serveur fait foi
    expect(http.expectOne((r) => r.url.startsWith('api/config')).request.url).toMatch(/\?v=\d+$/);
  });

  it('affiche le refus du serveur pour un réglage de machine hors bornes', () => {
    const { fixture, http, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="printer"]')!.click();
    fixture.detectChanges();
    input(el, '#m-time', '5');
    el.querySelector<HTMLButtonElement>('#save-printer')!.click();
    http.expectOne('api/admin/printer').flush({ error: 'Requête invalide.', fields: ['timeFactor'] }, { status: 422, statusText: 'x' });
    fixture.detectChanges();
    expect(text(fixture, '#admin-message')).toBe('Saisie refusée : timeFactor.');
  });

  it('règle la livraison, la TVA et le vendeur, sans jamais envoyer le compteur de factures', () => {
    const { fixture, http, c, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="shop"]')!.click();
    fixture.detectChanges();
    expect(text(fixture, '#payment-state')).toContain('Désactivé');
    expect(text(fixture, '#invoice-next')).toContain('n° 1');
    input(el, '#s-pickup', false);
    input(el, '#s-flat', '12.50');
    input(el, '#s-free', '');                                       // vidé : valeur gardée
    input(el, '#s-free', '60');
    input(el, '#shipping-tiers .tier-grams', '800');
    input(el, '#shipping-tiers .tier-price', '5.90');
    c.setShippingTier(0, 0, 'abc');                                   // illisible : ignoré
    el.querySelector<HTMLButtonElement>('#add-shipping-tier')!.click();
    fixture.detectChanges();
    all(fixture, '.shipping-tier-remove')[1].click();
    fixture.detectChanges();
    expect(c.state()!.shop.shippingTiers).toEqual([[800, 590], [4000, 990]]);
    const mode = el.querySelector<HTMLSelectElement>('#s-vat-mode')!;
    mode.value = 'rate';
    mode.dispatchEvent(new Event('change'));
    input(el, '#s-vat-rate', '5.5');
    c.setVat('rate', '');                                             // taux vidé : gardé
    input(el, '#s-seller-name', 'Atelier Exemple');
    input(el, '#s-seller-siret', '123 456 789 00011');
    input(el, '#s-seller-vat', 'fr 123');
    const address = el.querySelector<HTMLTextAreaElement>('#s-seller-address')!;
    address.value = '1 place du Marché\n69000 Lyon';
    address.dispatchEvent(new Event('change'));
    el.querySelector<HTMLButtonElement>('#save-shop')!.click();
    const save = http.expectOne('api/admin/shop');
    expect(save.request.body).toEqual({
      pickupEnabled: false, shippingEnabled: true, shippingFlatCents: 1250, freeShippingOverCents: 6000,
      shippingTiers: [{ maxGrams: 800, priceCents: 590 }, { maxGrams: 4000, priceCents: 990 }],
      vatMode: 'rate', vatRate: 5.5, sellerName: 'Atelier Exemple', sellerAddress: '1 place du Marché\n69000 Lyon',
      sellerSiret: '12345678900011', sellerVatNumber: 'FR123', leadDays: 3, leadHoursPerDay: 8,
    });
    save.flush({ ...ADMIN_STATE.shop, paymentEnabled: true, paymentProvider: 'stripe', shippingTiers: [] });
    http.match(() => true);
    fixture.detectChanges();
    expect(text(fixture, '#admin-message')).toContain('Règles de vente enregistrées');
    expect(text(fixture, '#payment-state')).toContain('Actif (stripe)');
    expect(text(fixture, '#shipping-tiers')).toContain('Aucune tranche');
    mode.value = 'franchise';
    mode.dispatchEvent(new Event('change'));
    expect(c.state()!.shop.vatMode).toBe('franchise');
  });

  it('montre le prix ferme du tranchage, le G-code et l’écart à confirmer', () => {
    const { fixture, http, c, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="orders"]')!.click();
    const print = { type: 'print', name: 'potence.stl', details: 'PLA', qty: 1, unitCents: 900, feeCents: 300, totalCents: 1200,
      verified: true, fileName: 'potence.stl', fileSize: 10, hasFile: true, sliceMessage: '', firmUnitCents: null,
      firmTotalCents: null, sliceSeconds: null, sliceGrams: null, engineVersion: '', hasGcode: false };
    const lines = [
      { ...print, id: 1, sliceStatus: 'done', firmUnitCents: 1500, firmTotalCents: 1800, sliceSeconds: 3900, sliceGrams: 42.5,
        engineVersion: 'PrusaSlicer-2.8.1', hasGcode: true },
      { ...print, id: 2, sliceStatus: 'failed', sliceMessage: 'hors du plateau' },
      { ...print, id: 3, sliceStatus: 'pending' },
      { ...print, id: 4, sliceStatus: 'unavailable' },
      { ...print, id: 5, sliceStatus: '' },
      { ...print, id: 6, sliceStatus: 'done', firmTotalCents: 1200, sliceSeconds: 60, sliceGrams: 1, hasGcode: false },
    ];
    const order = { id: 'abcdef12-34', status: 'paid', totalCents: 7200, currency: 'EUR', needsReview: false, customerEmail: 'a@b.fr',
      customerName: '', createdAt: '2026-11-26T10:30:00Z', lines, ...FOLLOW, deliveryMode: 'pickup', shippingCents: 0, shipName: '',
      shipAddress: '', shipPostcode: '', shipCity: '', shipCountry: '', vatCents: 0, invoiceNumber: null, paymentRef: '', priceToConfirm: true };
    http.expectOne('api/admin/orders').flush({ ...META, slicerEnabled: true, total: 1, orders: [order] });
    fixture.detectChanges();
    const items = all(fixture, '.admin-order ul li');
    expect(items[0].querySelector('.firm-price')!.textContent).toContain('Prix ferme 18,00');
    expect(items[0].querySelector('.firm-price')!.textContent).toContain('1 h 05');
    expect(items[0].querySelector<HTMLAnchorElement>('a.gcode')!.getAttribute('href')).toBe('api/admin/orders/abcdef12-34/gcode/1');
    expect(items[1].querySelector('.slice-state')!.textContent).toContain('Tranchage impossible : hors du plateau');
    expect(items[1].querySelector('.slice-state')!.classList).toContain('bad');
    expect(items[2].textContent).toContain('Tranchage en cours');
    expect(items[3].textContent).toContain('estimation conservée');
    expect(items[4].querySelector('.slice-state')).toBeNull();
    expect(items[5].querySelector('a.gcode')).toBeNull();
    expect(text(fixture, '.price-to-confirm')).toContain('Prix à confirmer');
    expect(c.sliceState('inconnu')).toBe('');
  });

  it('gère la vitrine : textes de l’atelier, pages légales et réalisations', () => {
    const { fixture, http, c, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="vitrine"]')!.click();
    fixture.detectChanges();
    expect(text(fixture, '#gallery-empty')).toContain('Aucune réalisation');
    const area = (selector: string, value: string) => {
      const field = el.querySelector<HTMLTextAreaElement | HTMLInputElement>(selector)!;
      field.value = value;
      field.dispatchEvent(new Event('change'));
      fixture.detectChanges();
    };
    area('#c-about', 'Atelier familial.');
    area('#c-email', 'a@b.fr');
    area('#c-phone', '01 23');
    area('#c-address', 'Lyon');
    area('#c-legal', 'Éditeur : …');
    area('#c-cgv', 'Article 1');
    area('#c-privacy', 'Données : …');
    el.querySelector<HTMLButtonElement>('#save-content')!.click();
    const save = http.expectOne('api/admin/content');
    expect(save.request.body).toEqual({ about: 'Atelier familial.', contactEmail: 'a@b.fr', contactPhone: '01 23', contactAddress: 'Lyon',
      legalMentions: 'Éditeur : …', cgv: 'Article 1', privacy: 'Données : …' });
    save.flush(save.request.body);
    http.match(() => true);
    expect(c.message()?.text).toContain('Textes enregistrés');

    // Ajout d'une réalisation : photo et description obligatoires
    const form = el.querySelector<HTMLFormElement>('#photo-form')!;
    const submit = () => form.dispatchEvent(new Event('submit', { cancelable: true }));
    submit();
    expect(c.message()?.text).toContain('Choisissez une photo');
    const file = new File([new Uint8Array([0x89, 0x50])], 'vase.png', { type: 'image/png' });
    const picker = el.querySelector<HTMLInputElement>('#photo-file')!;
    const transfer = new DataTransfer();
    transfer.items.add(file);
    picker.files = transfer.files;
    submit();
    expect(c.message()?.text).toContain('texte alternatif');
    el.querySelector<HTMLInputElement>('#photo-alt')!.value = ' Vase orange ';
    el.querySelector<HTMLInputElement>('#photo-caption')!.value = 'Vase';
    el.querySelector<HTMLInputElement>('#photo-material')!.value = 'PETG';
    c.busy.set(false);
    submit();
    const add = http.expectOne((r) => r.url === 'api/admin/gallery');
    expect(add.request.method).toBe('POST');
    expect(add.request.body).toBe(file);
    expect(add.request.headers.get('Content-Type')).toBe('image/png');
    expect(add.request.params.get('alt')).toBe('Vase orange');
    add.flush({ id: 1, url: 'medias/a.png', alt: 'Vase orange', caption: 'Vase', material: 'PETG', position: 1 });
    expect(el.querySelector<HTMLInputElement>('#photo-alt')!.value).toBe('');
    http.expectOne('api/admin/state').flush({ ...structuredClone(ADMIN_STATE),
      gallery: [{ id: 1, url: 'medias/a.png', alt: 'Vase orange', caption: 'Vase', material: 'PETG', position: 1 },
                { id: 2, url: 'medias/b.png', alt: 'Crochet', caption: '', material: '', position: 2 }] });
    http.match(() => true);
    fixture.detectChanges();
    area('.admin-photo .p-alt', 'Vase spirale');
    area('.admin-photo .p-caption', 'Spirale');
    area('.admin-photo .p-material', 'PLA');
    area('.admin-photo .p-position', '');                          // vidé : ordre gardé
    area('.admin-photo .p-position', '4');
    el.querySelector<HTMLButtonElement>('.save-photo')!.click();
    const saved = http.expectOne('api/admin/gallery/1');
    expect(saved.request.body).toEqual({ alt: 'Vase spirale', caption: 'Spirale', material: 'PLA', position: 4 });
    saved.flush({});
    http.match(() => true);
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('.remove-photo')!.click();
    const removed = http.expectOne('api/admin/gallery/1');
    expect(removed.request.method).toBe('DELETE');
    removed.flush(null);
    http.match(() => true);
    expect(c.message()?.text).toBe('Réalisation retirée du site.');

    // Délais dans l'onglet Vente
    el.querySelector<HTMLButtonElement>('[data-tab="shop"]')!.click();
    fixture.detectChanges();
    input(el, '#s-lead-days', '5');
    input(el, '#s-lead-hours', '');
    expect([c.state()!.shop.leadDays, c.state()!.shop.leadHoursPerDay]).toEqual([5, 8]);
  });

  it('liste ce qui reste à faire avant l’ouverture, calculé par le serveur', () => {
    const { fixture, http, c, el } = open();
    expect(c.remaining()).toBe(0);
    expect(c.ready()).toBeFalse();                                     // pas encore vérifié : jamais « prêt »
    el.querySelector<HTMLButtonElement>('[data-tab="launch"]')!.click();
    fixture.detectChanges();
    expect(text(fixture, '#admin-launch')).toContain('Vérification');
    http.expectOne('api/admin/checklist').flush([
      { id: 'https', label: 'Site servi en HTTPS', ok: false, detail: 'Indiquez votre nom de domaine.' },
      { id: 'sauvegarde', label: 'Sauvegarde récente', ok: true, detail: 'Dernière sauvegarde réussie : 01/12/2026 03:00 (UTC).' },
      { id: 'e-mail', label: 'Envoi d’e-mails configuré', ok: false, detail: 'Variables SMTP_*.' },
    ]);
    fixture.detectChanges();
    expect(text(fixture, '#launch-summary')).toBe('Points à régler avant l’ouverture : 2');
    const items = all(fixture, '#checklist li');
    expect(items.map((li) => li.querySelector('.check-mark')!.textContent)).toEqual(['✗', '✓', '✗']);
    expect(items[1].classList).toContain('ok');
    expect(items[0].textContent).toContain('(à faire)');
    el.querySelector<HTMLButtonElement>('#refresh-checklist')!.click();
    http.expectOne('api/admin/checklist').flush([{ id: 'https', label: 'Site servi en HTTPS', ok: true, detail: 'Connexion chiffrée.' }]);
    fixture.detectChanges();
    expect(text(fixture, '#launch-summary')).toBe('Tout est prêt.');
    c.open('launch');
    http.expectOne('api/admin/checklist').flush({}, { status: 500, statusText: 'x' });
    expect(c.message()?.error).toBeTrue();
  });

  it('montre la livraison et la facture de chaque commande', () => {
    const { fixture, http, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="orders"]')!.click();
    const base = { id: 'abcdef12-34', status: 'paid', totalCents: 1670, currency: 'EUR', needsReview: false, customerEmail: 'a@b.fr',
      customerName: '', createdAt: '2026-11-26T10:30:00Z', lines: QUOTE.lines, ...FOLLOW, vatCents: 0, paymentRef: '' };
    const shipped = { ...base, deliveryMode: 'shipping', shippingCents: 690, shipName: 'Camille', shipAddress: '12 rue des Lilas',
      shipPostcode: '75011', shipCity: 'Paris', shipCountry: 'FR', invoiceNumber: 7 };
    const pickup = { ...base, id: 'fedcba98-76', deliveryMode: 'pickup', shippingCents: 0, shipName: '', shipAddress: '',
      shipPostcode: '', shipCity: '', shipCountry: '', invoiceNumber: null };
    http.expectOne('api/admin/orders').flush({ ...META, total: 2, orders: [shipped, pickup] });
    fixture.detectChanges();
    const [first, second] = all(fixture, '.admin-order .delivery-info');
    expect(first.textContent).toContain('Envoi');
    expect(first.textContent).toContain('12 rue des Lilas');
    expect(first.querySelector('.invoice-link')!.getAttribute('href')).toBe('facture/jeton-de-suivi-000000000000000');
    expect(second.textContent).toContain('Retrait à l’atelier');
    expect(second.querySelector('.invoice-link')).toBeNull();
  });

  it('modifie, ajoute et supprime un produit', () => {
    const { fixture, http, c, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="products"]')!.click();
    fixture.detectChanges();
    const row = 'tr[data-id="crochet"] ';
    input(el, row + '.f-name', 'Crochet renforcé');
    input(el, row + '.f-priceCents', '5.90');
    input(el, row + '.f-priceCents', '');            // vidé : 5,90 conservé
    input(el, row + '.f-active', false);
    input(el, row + '.f-icon', 'box');
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>(row + '.save')!.click();
    const save = http.expectOne('api/admin/products/crochet');
    expect(save.request.body).toEqual({ name: 'Crochet renforcé', category: 'Maison', priceCents: 590, icon: 'box', description: 'Solide', active: false, weightGrams: 100 });
    save.flush({});
    http.expectOne('api/admin/state').flush(structuredClone(ADMIN_STATE));
    http.match((r) => r.url.startsWith('api/config'));
    fixture.detectChanges();
    expect(text(fixture, '#admin-message')).toBe('« Crochet renforcé » enregistré.');

    el.querySelector<HTMLButtonElement>('tr.new .create')!.click();        // sans nom
    expect(c.message()).toEqual({ text: 'Donnez un nom avant d’ajouter.', error: true });
    input(el, 'tr.new .f-name', 'Crochet');                                // même identifiant qu'un produit existant
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('tr.new .create')!.click();
    expect(c.message()?.text).toBe('Un élément porte déjà ce nom.');
    http.expectNone('api/admin/products/crochet');

    input(el, 'tr.new .f-name', 'Dessous de verre');
    fixture.detectChanges();
    input(el, 'tr.new .f-category', 'Maison');
    fixture.detectChanges();
    input(el, 'tr.new .f-priceCents', '7');
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('tr.new .create')!.click();
    const created = http.expectOne('api/admin/products/dessous-de-verre');
    expect(created.request.body).toEqual(jasmine.objectContaining({ name: 'Dessous de verre', category: 'Maison', priceCents: 700, active: true }));
    created.flush({});
    http.expectOne('api/admin/state').flush(structuredClone(ADMIN_STATE));
    http.match((r) => r.url.startsWith('api/config'));
    fixture.detectChanges();
    expect(el.querySelector<HTMLInputElement>('tr.new .f-name')!.value).toBe('');    // formulaire remis à zéro

    el.querySelector<HTMLButtonElement>(row + '.delete')!.click();
    const removed = http.expectOne('api/admin/products/crochet');
    expect(removed.request.method).toBe('DELETE');
    removed.flush(null);
    expect(c.message()?.text).toBe('« Crochet mural » supprimé.');
    http.match(() => true);
  });

  it('gère matières, qualités et couleurs avec le même tableau', () => {
    const { fixture, http, c, el } = open();
    for (const [tab, field, value, expected] of [
      ['materials', '.f-density', '1.3', { density: 1.3 }],
      ['qualities', '.f-label', 'Très fin', { label: 'Très fin' }],
      ['colors', '.f-hex', '#112233', { hex: '#112233' }],
    ] as const) {
      el.querySelector<HTMLButtonElement>(`[data-tab="${tab}"]`)!.click();
      fixture.detectChanges();
      input(el, `#admin-${tab} tbody tr:first-child ${field}`, value);
      fixture.detectChanges();
      el.querySelector<HTMLButtonElement>(`#admin-${tab} tbody tr:first-child .save`)!.click();
      const save = http.expectOne((r) => r.url.startsWith(`api/admin/${tab}/`));
      expect(save.request.body).toEqual(jasmine.objectContaining(expected as Record<string, unknown>));
      save.flush({});
      http.match(() => true).forEach((r) => r.request.url.endsWith('state') && r.flush(structuredClone(ADMIN_STATE)));
      fixture.detectChanges();
    }
    expect(c.items({ kind: 'colors', label: '', singular: '', fields: [] }).length).toBe(1);

    el.querySelector<HTMLButtonElement>('[data-tab="materials"]')!.click();
    fixture.detectChanges();
    input(el, '#admin-materials tbody tr:first-child .f-density', '');     // champ vidé : densité conservée
    expect(c.state()!.materials[0]['density']).toBe(1.24);
  });

  it('affiche les commandes reçues', () => {
    const { fixture, http, c, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="orders"]')!.click();
    fixture.detectChanges();
    expect(text(fixture, '#admin-orders')).toContain('Chargement');
    const order = { id: 'abcdef12-34', status: 'pending_payment', totalCents: 980, currency: 'EUR', needsReview: true, customerEmail: 'camille@exemple.fr', customerName: 'Camille Martin', createdAt: '2026-11-26T10:30:00Z', lines: QUOTE.lines, ...FOLLOW };
    http.expectOne('api/admin/orders').flush({ ...META, total: 2, orders: [order, { ...order, id: 'ancienne-00', customerEmail: '', customerName: '' }, { ...order, id: 'sans-nom-000', customerName: '' }] });
    fixture.detectChanges();
    expect(el.querySelector<HTMLAnchorElement>('.customer-email')!.getAttribute('href')).toBe('mailto:camille@exemple.fr');
    expect(text(fixture, '.admin-order .contact')).toContain('Camille Martin');
    expect(all(fixture, '.admin-order .contact')[1].textContent).toContain('avant la saisie des coordonnées');
    expect(all(fixture, '.admin-order .contact')[2].textContent).toContain('nom non précisé');

    el.querySelector<HTMLButtonElement>('.delete-order')!.click();
    const removed = http.expectOne('api/admin/orders/abcdef12-34');
    expect(removed.request.method).toBe('DELETE');
    removed.flush(null);
    expect(c.message()?.text).toBe('Commande ABCDEF12 supprimée, coordonnées et fichiers du client compris.');   // le message reste affiché
    http.expectOne('api/admin/orders').flush({ ...META, total: 1, orders: [order] });
    http.match(() => true);
    fixture.detectChanges();
    expect(text(fixture, '.admin-order')).toContain('ABCDEF12');
    expect(text(fixture, '.admin-order')).toContain('En attente de paiement');
    expect(text(fixture, '.admin-order')).toContain('Mesures à vérifier');
    expect(text(fixture, '.admin-order ul')).toContain('2 × Crochet mural');
    expect(c.status('paid')).toBe('Payée');
    expect(c.status('inconnu')).toBe('inconnu');
  });

  it('fait avancer une commande, filtre par état, garde une note interne et montre le sort des e-mails', () => {
    const { fixture, http, c, el } = open();
    expect(c.status('paid')).toBe('paid');                           // libellés pas encore chargés
    el.querySelector<HTMLButtonElement>('[data-tab="orders"]')!.click();
    const order = {
      id: 'abcdef12-34', status: 'printing', totalCents: 980, currency: 'EUR', needsReview: false, customerEmail: 'a@b.fr',
      customerName: '', createdAt: '2026-11-26T10:30:00Z', lines: QUOTE.lines, ...FOLLOW, note: 'Rappeler',
      next: ['shipped', 'ready', 'cancelled'],
      events: [{ status: 'pending_payment', at: '2026-11-26T10:30:00Z', emailStatus: 'sent' },
               { status: 'paid', at: '2026-11-26T11:00:00Z', emailStatus: 'failed' },
               { status: 'printing', at: '2026-11-26T12:00:00Z', emailStatus: '' }],
    };
    const done = { ...order, id: 'fedcba98-76', status: 'done', next: [] };
    http.expectOne('api/admin/orders').flush({ total: 2, orders: [order, done], mailEnabled: false, statuses: STATUSES });
    fixture.detectChanges();
    expect(text(fixture, '#mail-disabled')).toContain('aucun serveur SMTP');
    expect(all(fixture, '.admin-order')[1].querySelector('.order-actions')).toBeNull();   // terminée : plus rien à faire
    const history = all(fixture, '.admin-order')[0].querySelectorAll('.order-history li');
    expect(Array.from(history).map((li) => li.textContent)).toEqual([
      jasmine.stringContaining('e-mail envoyé'), jasmine.stringContaining('e-mail NON envoyé'), jasmine.stringContaining('e-mail en cours')]);
    expect(history[1].classList).toContain('bad');
    expect(c.mailState('disabled')).toBe('e-mail désactivé');
    expect(text(fixture, '.tracking-url')).toBe(`${location.origin}/suivi/jeton-de-suivi-000000000000000`);
    expect(el.querySelector<HTMLTextAreaElement>('.order-note')!.value).toBe('Rappeler');

    // Expédition avec numéro de suivi
    el.querySelector<HTMLInputElement>('.tracking-number')!.value = ' 6A123 ';
    el.querySelector<HTMLButtonElement>('.advance[data-status="shipped"]')!.click();
    const shipped = http.expectOne('api/admin/orders/abcdef12-34/status');
    expect(shipped.request.method).toBe('PUT');
    expect(shipped.request.body).toEqual({ status: 'shipped', trackingNumber: '6A123' });
    shipped.flush({ ...order, status: 'shipped', trackingNumber: '6A123', next: ['done'] });
    http.match(() => true);
    fixture.detectChanges();
    expect(c.message()?.text).toBe('Commande ABCDEF12 : « Expédiée ».');
    expect(text(fixture, '.admin-order .order-status')).toBe('Expédiée');
    expect(all(fixture, '.tracking-number').length).toBe(0);

    // Autre état : le numéro de suivi n'est pas envoyé
    el.querySelector<HTMLButtonElement>('.advance[data-status="done"]')!.click();
    const finished = http.expectOne('api/admin/orders/abcdef12-34/status');
    expect(finished.request.body).toEqual({ status: 'done', trackingNumber: '' });
    finished.flush({ error: 'Passage impossible.' }, { status: 409, statusText: 'x' });
    expect(c.message()).toEqual({ text: 'Passage impossible.', error: true });
    c.advance(order as never, 'shipped', null);                     // sans champ : aucun numéro
    expect(http.expectOne('api/admin/orders/abcdef12-34/status').request.body.trackingNumber).toBe('');
    http.match(() => true);
    c.busy.set(false);

    // Note interne
    el.querySelector<HTMLTextAreaElement>('.order-note')!.value = 'Client prévenu';
    el.querySelector<HTMLButtonElement>('.save-note')!.click();
    const note = http.expectOne('api/admin/orders/abcdef12-34/note');
    expect(note.request.body).toEqual({ note: 'Client prévenu' });
    note.flush({ ...order, note: 'Client prévenu' });
    http.match(() => true);
    expect(c.message()?.text).toBe('Note enregistrée.');
    expect(c.orders()!.orders[0].note).toBe('Client prévenu');

    // Filtre
    el.querySelector<HTMLButtonElement>('#order-filter [data-status="paid"]')!.click();
    const filtered = http.expectOne((r) => r.url === 'api/admin/orders');
    expect(filtered.request.params.get('status')).toBe('paid');
    filtered.flush({ ...META, total: 2, orders: [] });
    fixture.detectChanges();
    expect(text(fixture, '#orders-total')).toContain('dans cet état');
    el.querySelector<HTMLButtonElement>('#order-filter [data-status=""]')!.click();
    expect(http.expectOne((r) => r.url === 'api/admin/orders').request.params.has('status')).toBeFalse();
  });

  it('propose le fichier de chaque impression, ou signale qu’il faut le demander au client', () => {
    const { fixture, http, c, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="orders"]')!.click();
    const print = { type: 'print', name: 'potence.stl', details: 'PLA', qty: 1, unitCents: 900, feeCents: 300, totalCents: 1200, verified: false };
    const lines = [
      { ...QUOTE.lines[0], id: 1, fileName: '', fileSize: 0, hasFile: false },
      { ...print, id: 2, fileName: 'potence.stl', fileSize: 1234, hasFile: true },
      { ...print, id: 3, fileName: '', fileSize: 0, hasFile: false },
    ];
    const order = { id: 'abcdef12-34', status: 'pending_payment', totalCents: 2180, currency: 'EUR', needsReview: true, customerEmail: 'a@b.fr', customerName: '', createdAt: '2026-11-26T10:30:00Z', lines, ...FOLLOW };
    http.expectOne('api/admin/orders').flush({ ...META, total: 1, orders: [order] });
    fixture.detectChanges();
    const links = all(fixture, '.admin-order a.download') as HTMLAnchorElement[];
    expect(links.length).toBe(1);
    expect(links[0].getAttribute('href')).toBe('api/admin/orders/abcdef12-34/files/2');
    expect(links[0].hasAttribute('download')).toBeTrue();
    expect(all(fixture, '.admin-order .file-missing').length).toBe(1);   // la ligne de la boutique n'attend pas de fichier
    expect(text(fixture, '.admin-order .file-missing')).toBe('Fichier à demander au client');
    expect(c.date('2026-11-26T10:30:00Z')).toMatch(/26\/11\/2026/);

    c.open('orders');
    http.expectOne('api/admin/orders').flush({ ...META, total: 0, orders: [] });
    fixture.detectChanges();
    expect(text(fixture, '#admin-orders')).toContain('Aucune commande');
    c.open('orders');
    http.expectOne('api/admin/orders').flush({}, { status: 500, statusText: 'x' });
    expect(c.message()?.error).toBeTrue();
  });

  it('explique un refus du serveur et referme l’écran si la session a expiré', () => {
    const { fixture, http, c } = open();
    c.savePricing();
    http.expectOne('api/admin/pricing').flush({ error: 'Requête invalide.', fields: ['discounts.0.minQty'] }, { status: 422, statusText: 'x' });
    expect(c.message()).toEqual({ text: 'Saisie refusée : discounts.0.minQty.', error: true });
    expect(c.authenticated()).toBeTrue();

    c.savePricing();
    http.expectOne('api/admin/pricing').flush({ error: 'Connexion requise.' }, { status: 401, statusText: 'x' });
    fixture.detectChanges();
    expect(c.authenticated()).toBeFalse();
    expect(c.state()).toBeNull();
    expect(all(fixture, '#admin-password').length).toBe(1);
  });

  it('se déconnecte même si le serveur ne répond pas', () => {
    for (const fail of [false, true]) {
      TestBed.resetTestingModule();
      const { fixture, http, c, el } = open();
      el.querySelector<HTMLButtonElement>('#admin-logout')!.click();
      const logout = http.expectOne('api/admin/logout');
      if (fail) logout.error(new ProgressEvent('error')); else logout.flush(null);
      fixture.detectChanges();
      expect(c.authenticated()).toBeFalse();
      expect(c.orders()).toBeNull();
      expect(all(fixture, '.admin-tabs').length).toBe(0);
    }
  });

  it('ajoute puis supprime une qualité, désignée par son libellé', () => {
    const { fixture, http, c, el } = open();
    el.querySelector<HTMLButtonElement>('[data-tab="qualities"]')!.click();
    fixture.detectChanges();
    input(el, '#admin-qualities tr.new .f-label', 'Ultra fin');
    el.querySelector<HTMLButtonElement>('#admin-qualities tr.new .create')!.click();
    http.expectOne('api/admin/qualities/ultra-fin').flush({});
    expect(c.message()?.text).toBe('« Ultra fin » ajouté.');
    http.match(() => true).forEach((r) => r.request.url.endsWith('state') && r.flush(structuredClone(ADMIN_STATE)));
    fixture.detectChanges();
    el.querySelector<HTMLButtonElement>('#admin-qualities tr[data-id="standard"] .delete')!.click();
    http.expectOne('api/admin/qualities/standard').flush({ error: 'Impossible de supprimer le dernier élément : le site en a besoin.' }, { status: 409, statusText: 'x' });
    expect(c.message()).toEqual({ text: 'Impossible de supprimer le dernier élément : le site en a besoin.', error: true });
  });

  it('reste cohérent tant que les réglages ne sont pas chargés, ou si la session se ferme en cours d’enregistrement', () => {
    const closed = open(401);
    expect(closed.c.wastePercent()).toBe(0);
    expect(closed.c.items({ kind: 'products', label: '', singular: '', fields: [] })).toEqual([]);
    closed.c.setPrice('minUnitCents', '9');
    closed.c.setPrinter('timeFactor', '1.2');
    closed.c.setShopFlag('pickupEnabled', false);
    closed.c.setContent('about', 'x');
    closed.c.editPhoto({ id: 1, url: '', alt: '', caption: '', material: '', position: 0 }, 'alt', 'y');
    (closed.c as unknown as { replaceOrder(o: unknown): void }).replaceOrder({ id: 'x' });
    expect(closed.c.orders()).toBeNull();
    closed.c.edit({ kind: 'products', label: '', singular: '', fields: [] }, { id: 'x', position: 0 }, 'name', 'text', { value: 'y' } as unknown as EventTarget);
    expect(closed.c.state()).toBeNull();

    TestBed.resetTestingModule();
    const { http, c } = open();
    const before = c.state()!.products;
    c.edit({ kind: 'products', label: '', singular: '', fields: [] }, { id: 'fantome', position: 0 }, 'name', 'text', { value: 'y' } as unknown as EventTarget);
    expect(c.state()!.products).toEqual(before);     // une ligne inconnue ne modifie rien
    c.savePricing();
    c.logout();
    http.expectOne('api/admin/logout').flush(null);
    http.expectOne('api/admin/pricing').flush(ADMIN_STATE.pricing);        // la réponse arrive après la déconnexion
    expect(c.state()).toBeNull();
    c.authenticated.set(true);
    c.state.set(structuredClone(ADMIN_STATE));
    c.savePrinter();
    c.logout();
    http.expectOne('api/admin/logout').flush(null);
    http.expectOne('api/admin/printer').flush(ADMIN_STATE.printer);        // idem pour la machine
    expect(c.state()).toBeNull();
    c.authenticated.set(true);
    c.state.set(structuredClone(ADMIN_STATE));
    c.saveShop();
    c.logout();
    http.expectOne('api/admin/logout').flush(null);
    http.expectOne('api/admin/shop').flush(ADMIN_STATE.shop);              // idem pour la vente
    expect(c.state()).toBeNull();
    c.authenticated.set(true);
    c.state.set(structuredClone(ADMIN_STATE));
    c.saveContent();
    c.logout();
    http.expectOne('api/admin/logout').flush(null);
    http.expectOne('api/admin/content').flush(ADMIN_STATE.content);        // idem pour les textes
    expect(c.state()).toBeNull();
    http.match(() => true);
  });

  it('signale un état illisible au chargement', () => {
    const context = setup(AdminComponent);
    flushConfig(context.http);
    context.http.expectOne('api/admin/session').flush({ authenticated: true, username: 'admin', provisional: false });
    context.http.expectOne('api/admin/state').error(new ProgressEvent('error'));
    expect(context.fixture.componentInstance.message()?.text).toContain('Serveur injoignable');
  });
});

// ── Page de devis ──────────────────────────────────────────────────────────
describe('page de devis', () => {
  const event = (value: string | number, checked = false) => ({ target: { value: String(value), checked } }) as unknown as Event;

  async function open(config: AppConfig = CONFIG) {
    const context = setup(HomeComponent);
    context.fixture.detectChanges();
    flushConfig(context.http, config);
    context.fixture.detectChanges();
    const c = context.fixture.componentInstance;
    const settle = async (): Promise<void> => {
      TestBed.flushEffects();
      await wait(400);                               // debounce du devis
      context.fixture.detectChanges();
    };
    const quote = async (answer: object | null = ESTIMATE) => {
      await settle();
      const requests = context.http.match('api/quotes/print');
      const last = requests[requests.length - 1];
      if (!last) throw new Error('aucune demande de devis n’est partie');
      if (answer) last.flush(answer); else last.flush('x', { status: 500, statusText: 'Panne' });
      context.fixture.detectChanges();
      return last.request.body;
    };
    return { ...context, c, quote, settle };
  }

  afterEach(() => TestBed.inject(HttpTestingController).match(() => true));

  it('montre la fiche de la matière, l’aide aux réglages et le délai estimé', async () => {
    const { fixture, c, quote } = await open();
    const el = fixture.nativeElement as HTMLElement;
    expect(text(fixture, '#material-advice')).toContain('Prototypes');
    expect(text(fixture, '#material-advice')).toContain('Jusqu’à 55 °C');
    expect(all(fixture, 'details.help').length).toBe(3);
    expect(text(fixture, '#help-infill summary')).toContain('remplissage');
    c.select('material', { target: { value: 'petg' } } as unknown as Event);
    fixture.detectChanges();
    expect(all(fixture, '#material-advice').length).withContext('fiche vide : rien à montrer').toBe(0);
    expect(text(fixture, '#est-lead')).toBe('—');
    c.loadDemo();
    await quote();
    expect(text(fixture, '#est-lead')).toBe('4 jours ouvrés');
    expect(el.querySelector('#realisations')).withContext('galerie vide : masquée').toBeNull();
    expect(el.querySelector('#a-propos')).toBeNull();
    fixture.destroy();
  });

  it('présente les réalisations et l’atelier quand le gérant les a renseignés', async () => {
    const { fixture } = await open({
      ...CONFIG,
      gallery: [{ id: 1, url: 'medias/a.png', alt: 'Vase orange', caption: 'Vase', material: 'PETG' },
                { id: 2, url: 'medias/b.png', alt: 'Crochet', caption: '', material: '' }],
      site: { ...CONFIG.site, about: 'Atelier familial.', contactEmail: 'a@b.fr', contactPhone: '01 23 45 67 89', contactAddress: 'Lyon' },
    });
    const imgs = all(fixture, '#realisations img') as HTMLImageElement[];
    expect(imgs.map((i) => i.alt)).toEqual(['Vase orange', 'Crochet']);
    expect(imgs[0].getAttribute('loading')).toBe('lazy');
    expect(all(fixture, '#realisations figcaption').map((f) => f.textContent!.trim())).toEqual(['Vase · PETG']);
    expect(text(fixture, '#a-propos .about')).toBe('Atelier familial.');
    expect((fixture.nativeElement as HTMLElement).querySelector('#a-propos a[href^="tel:"]')!.getAttribute('href')).toBe('tel:0123456789');
    fixture.destroy();
    const bare = await open({ ...CONFIG, site: { ...CONFIG.site, about: 'Seul.' } });
    expect(all(bare.fixture, '#a-propos a').length).toBe(0);
    expect(all(bare.fixture, '#a-propos address span').length).toBe(0);
    bare.fixture.destroy();
  });

  it('choisit les réglages par défaut dès que le catalogue arrive', async () => {
    const { fixture, c } = await open();
    expect([c.material(), c.quality(), c.color()]).toEqual(['pla', 'standard', 'orange']);
    c.setScale(event(150));                          // aucun fichier : le réglage est mémorisé, rien à recalculer
    await wait(250);
    expect(c.loaded()).toBeFalse();
    expect(c.needsSupports()).toBeFalse();
    expect(c.materialNames()).toBe('PLA · PETG');
    expect(c.materialNote()).toBe('Standard');
    expect(c.dims()).toBe('');
    expect(text(fixture, '#est-total')).toBe('—');
    fixture.destroy();
  });

  it('charge la pièce d’exemple, la mesure, demande le prix au serveur et l’affiche', async () => {
    const { fixture, c, quote } = await open();
    c.loadDemo();
    expect(c.loaded()).toBeTrue();
    expect(c.dims()).toBe('60,0 × 24,0 × 50,0 mm');
    expect(c.needsSupports()).toBeTrue();
    expect(c.quoting()).toBeTrue();                  // pièce chargée, prix pas encore reçu : rien de commandable
    const body = await quote();
    expect(body.options).toEqual({ material: 'pla', quality: 'standard', color: 'orange', infill: 0.2, withSupports: true });
    expect(body.geometry.height).toBeCloseTo(50, 3);
    expect(body.geometry.supportVolume).toBeGreaterThan(0);
    expect(JSON.stringify(body)).not.toMatch(/cents|price/i);
    expect(text(fixture, '#est-total')).toContain('8,95');
    expect(c.quoting()).toBeFalse();
    c.setQty(event(3));
    expect(c.quoting()).toBeTrue();                  // dès la saisie, avant même l'envoi au serveur
    c.setQty(event(1));
    expect(c.quoting()).toBeFalse();                 // retour aux réglages du prix affiché
    fixture.destroy();
  });

  it('recalcule à chaque réglage : rotation, échelle, supports, matière, quantité', async () => {
    const { fixture, c, quote } = await open();
    c.loadDemo();
    await quote();

    c.rotate('x', 1);
    expect(c.size()[2]).toBeCloseTo(24, 3);
    c.setRotStep(event(45));
    c.rotate('z', -1);
    expect(c.rotStep()).toBe(45);
    c.reset();
    expect(c.dims()).toBe('60,0 × 24,0 × 50,0 mm');

    c.autoOrient();
    expect(c.needsSupports()).toBeFalse();           // couchée, l'équerre n'a plus de surplomb
    c.reset();

    c.setScale(event(200));
    c.setOverhang(event(60));
    c.setSupports(event('', false));
    c.setColor(event('noir'));
    await wait(250);                                  // un seul recalcul par image affichée
    expect(c.size()[0]).toBeCloseTo(120, 3);
    expect([c.overhang(), c.supportsOn(), c.color()]).toEqual([60, false, 'noir']);

    c.setScale(event('abc'));
    c.setOverhang(event(999));
    c.setInfill(event(2));
    c.setQty(event(7.9));
    c.select('material', event('petg'));
    c.select('quality', event('fine'));
    await wait(250);
    expect([c.scale(), c.overhang(), c.infill(), c.qty(), c.material(), c.quality()]).toEqual([100, 80, 5, 7, 'petg', 'fine']);
    const body = await quote();
    expect(body.qty).toBe(7);
    expect(body.options).toEqual({ material: 'petg', quality: 'fine', color: 'noir', infill: 0.05, withSupports: false });
    fixture.destroy();
  });

  it('« poser une face » : active le mode, pose la pièce sur la face cliquée, puis le désactive', async () => {
    const { fixture, c } = await open();
    c.loadDemo();
    c.togglePick();
    expect(c.pickMode()).toBeTrue();
    const viewer = (c as unknown as { viewer: { onFacePick: (n: THREE.Vector3) => void; pickMode: boolean } }).viewer;
    expect(viewer.pickMode).toBeTrue();
    viewer.onFacePick(new THREE.Vector3(2, 0, 0));
    expect(c.pickMode()).toBeFalse();
    expect(c.size()[2]).toBeCloseTo(60, 3);          // la face « +X » repose sur le plateau
    fixture.destroy();
  });

  // ── Axe 9 : la pièce en 3D ──
  type ViewerSpy = {
    onFacePick: (n: THREE.Vector3) => void; onPointPick: (p: THREE.Vector3) => void;
    pickMode: boolean; measureMode: boolean; bed: number[]; clip: THREE.Plane;
  };
  const viewerOf = (c: HomeComponent) => (c as unknown as { viewer: ViewerSpy }).viewer;

  it('mesure la distance entre deux points cliqués, puis recommence au troisième', async () => {
    const { fixture, c } = await open();
    c.loadDemo();
    c.togglePick();
    c.toggleMeasure();
    expect([c.measureMode(), c.pickMode()]).withContext('un seul mode à la fois').toEqual([true, false]);
    const viewer = viewerOf(c);
    expect([viewer.measureMode, viewer.pickMode]).toEqual([true, false]);
    fixture.detectChanges();
    expect(text(fixture, '#measure-hint')).toContain('Cliquez deux points');
    viewer.onPointPick(new THREE.Vector3(0, 0, 0));
    expect(c.measured()).toBeNull();
    viewer.onPointPick(new THREE.Vector3(30, 40, 0));
    expect(c.measured()).toBeCloseTo(50, 6);
    fixture.detectChanges();
    expect(text(fixture, '#measure-value')).toBe('50,0 mm');
    viewer.onPointPick(new THREE.Vector3(1, 1, 1));
    expect(c.measurePoints().length).toBe(1);
    c.togglePick();
    expect([c.measureMode(), c.pickMode()]).toEqual([false, true]);
    c.toggleMeasure();
    c.rotate('x', 1);
    expect(c.measurePoints().length).withContext('la pièce a bougé : mesure effacée').toBe(0);
    c.toggleMeasure();
    expect(c.measureMode()).toBeFalse();
    fixture.destroy();
  });

  it('aperçu des couches : coupe la pièce à la hauteur choisie, pièce entière en haut', async () => {
    const { fixture, c } = await open();
    c.loadDemo();
    c.setLayer(event(12.5));
    expect(c.layerCut()).toBe(12.5);
    expect(viewerOf(c).clip.constant).toBe(12.5);
    fixture.detectChanges();
    expect(text(fixture, '#layer-val')).toBe('12,5 mm');
    c.setLayer(event(999));
    expect(c.layerCut()).toBeNull();
    fixture.detectChanges();
    expect(text(fixture, '#layer-val')).toBe('pièce entière');
    c.setLayer(event(40));
    c.rotate('x', 1);                                 // 24 mm de haut : la coupe à 40 mm ne coupe plus rien
    expect(c.layerCut()).toBeNull();
    c.setLayer(event(10));
    c.rotate('x', -1);
    expect(c.layerCut()).withContext('coupe toujours dans la pièce : gardée').toBe(10);
    fixture.destroy();
  });

  it('repère les parois fines sur la pièce, à l’échelle choisie', async () => {
    const { fixture, c } = await open();
    c.checkWalls();                                   // rien de chargé : rien à mesurer
    expect(c.thin()).toBeNull();
    c.loadDemo();
    c.checkWalls();
    expect(c.thin()).not.toBeNull();
    expect(c.thinFaces()).toBe(0);
    fixture.detectChanges();
    expect(text(fixture, '#walls-info')).toContain('Aucune paroi');
    c.setScale(event(5));                             // réduite à 5 % : les parois passent sous 0,8 mm
    await wait(250);
    expect(c.thinFaces()).toBeGreaterThan(0);
    fixture.detectChanges();
    expect(text(fixture, '#walls-info')).toContain('en violet');
    expect(text(fixture, '#legend')).toContain('Paroi fine');
    c.thin.set({ values: c.thin()!.values, sampled: true });
    fixture.detectChanges();
    expect(text(fixture, '#walls-info')).toContain('échantillon');
    c.loadDemo();
    expect(c.thin()).withContext('nouveau fichier : contrôle à refaire').toBeNull();
    fixture.destroy();
  });

  it('compare des orientations, chacune chiffrée par le serveur, et applique celle choisie', async () => {
    const { fixture, c, http, quote } = await open();
    c.compareOrientations();                          // rien de chargé
    expect(c.comparing()).toBeFalse();
    c.loadDemo();
    await quote();
    c.compareOrientations();
    expect(c.comparing()).toBeTrue();
    const requests = http.match('api/quotes/print');
    expect(requests.length).toBe(c.offers() === null ? requests.length : 0);
    for (const r of requests) {
      expect(JSON.stringify(r.request.body)).not.toMatch(/cents|price/i);
      r.flush(ESTIMATE);
    }
    expect(c.comparing()).toBeFalse();
    const offers = c.offers()!;
    expect(offers.length).toBe(requests.length);
    expect(offers[0].label).toBe('La moins chère');
    expect(offers[0].estimate).toEqual(ESTIMATE as never);
    fixture.detectChanges();
    expect(all(fixture, '#offers li').length).toBe(offers.length);
    expect(text(fixture, '#offers li .offer-price')).toContain('8,95');
    c.rotate('x', 1);
    c.chooseOrientation(offers[0]);
    expect(c.needsSupports()).toBeFalse();            // la moins chère : sans support

    c.compareOrientations();                          // le serveur ne répond pas : pas de prix inventé
    http.match('api/quotes/print').forEach((r) => r.flush('x', { status: 500, statusText: 'Panne' }));
    expect(c.offers()!.every((o) => o.estimate === null)).toBeTrue();
    fixture.detectChanges();
    expect(text(fixture, '#offers')).toContain('prix indisponible');

    c.setScale(event(1000));                          // trop grande partout : rien à chiffrer
    await wait(400);
    http.match('api/quotes/print');
    c.compareOrientations();
    http.expectNone('api/quotes/print');
    expect(c.offers()!.every((o) => o.estimate === null)).toBeTrue();
    fixture.destroy();
  });

  it('dessine le vrai volume de la machine, et peint en rouge ce qui dépasse', async () => {
    const { fixture, c } = await open();
    c.loadDemo();
    const api = TestBed.inject(ApiService);
    api.config.update((cfg) => ({ ...cfg!, bed: [50, 50, 50] }));
    TestBed.flushEffects();
    expect(viewerOf(c).bed).toEqual([50, 50, 50]);
    expect(c.fits()).toBeFalse();
    fixture.detectChanges();
    expect(text(fixture, '#legend')).toContain('Hors du plateau');
    expect(text(fixture, '#fit-warning')).toContain('50 × 50 × 50');
    fixture.destroy();
  });

  it('rend la pièce dans l’aspect de la matière choisie', async () => {
    const { fixture, c } = await open();
    c.loadDemo();
    const material = () => (c as unknown as { viewer: { material: THREE.MeshStandardMaterial } }).viewer.material;
    expect(material().roughness).toBeCloseTo(0.65, 5);   // PLA : satiné
    c.select('material', event('petg'));
    await wait(250);
    expect(material().roughness).toBeCloseTo(0.28, 5);   // PETG : brillant
    fixture.destroy();
  });

  it('refuse le chiffrage d’une pièce plus grande que le plateau', async () => {
    const { fixture, c, quote, http, settle } = await open();
    c.loadDemo();
    await quote();
    expect(c.fits()).toBeTrue();
    c.setScale(event(1000));
    await wait(250);
    expect(c.fits()).toBeFalse();
    expect(c.estimate()).toBeNull();
    await settle();
    http.expectNone('api/quotes/print');
    c.addToCart();
    expect(TestBed.inject(CartService).items().length).toBe(0);
    fixture.destroy();
  });

  it('prévient quand le prix est indisponible et bloque l’ajout au panier', async () => {
    const { fixture, c, quote, cart } = await open();
    c.addToCart();                                   // rien de chargé
    c.autoOrient();
    c.loadDemo();
    await quote(null);
    expect(c.quoteError()).toContain('momentanément indisponible');
    c.addToCart();
    expect(cart.items().length).toBe(0);
    fixture.destroy();
  });

  it('ajoute la pièce au panier avec ses réglages, sans aucun prix', async () => {
    const { fixture, c, quote, cart } = await open();
    c.loadDemo();
    await quote();
    c.addToCart();
    const [item] = cart.items();
    expect(item.name).toBe('exemple-equerre.stl');
    expect(item.details).toBe('PLA · Orange · 0,20 mm · remplissage 20 % · avec supports · 60×24×50 mm');
    expect(item.order).toEqual(jasmine.objectContaining({ type: 'print', qty: 1 }));
    expect(JSON.stringify(item)).not.toMatch(/cents|price/i);

    c.setSupports(event('', false));
    await wait(250);
    await quote();
    c.addToCart();
    expect(cart.items()[1].details).toContain('sans support');
    expect(cart.open()).toBeTrue();
    expect(cart.files().size).withContext('l’exemple n’a pas de fichier à envoyer').toBe(0);

    const file = new File([stlCube(30)], 'cube.stl');
    await c.openFile(file);
    await wait(250);
    await quote();
    c.addToCart();
    expect(cart.files().get(cart.items()[2].key)).toBe(file);
    const order = cart.items()[2].order as { transform: { rotation: number[]; scale: number } };
    expect(order.transform).toEqual({ rotation: [0, 0, 0], scale: 1 });
    c.loadDemo();
    await wait(250);
    await quote();
    c.addToCart();
    expect(cart.files().size).withContext('l’exemple chargé ensuite n’hérite pas du fichier précédent').toBe(1);
    fixture.destroy();
  });

  it('ouvre un fichier STL déposé ou choisi, et explique un fichier refusé', async () => {
    const { fixture, c } = await open();
    await c.openFile(null);
    expect(c.loaded()).toBeFalse();

    await c.openFile(new File([stlCube(30)], 'cube.stl'));
    expect(c.fileName()).toBe('cube.stl');
    expect(c.dims()).toBe('30,0 × 30,0 × 30,0 mm');
    expect(c.loading()).toBeFalse();

    await c.openFile(new File(['x'], 'image.png'));
    expect(c.loadError()).toContain('Format non pris en charge');
    expect(c.fileName()).toBe('cube.stl');           // la pièce précédente reste en place

    const picker = { files: [new File([stlCube(10)], 'petit.stl')], value: 'C:\\fakepath\\petit.stl' };
    c.onFileInput({ target: picker } as unknown as Event);
    expect(picker.value).toBe('');                   // le même fichier peut être rechoisi
    await wait(300);
    expect(c.fileName()).toBe('petit.stl');
    expect(c.loadError()).toBe('');

    const prevented = jasmine.createSpy('preventDefault');
    c.onDragOver({ preventDefault: prevented } as unknown as DragEvent);
    expect(c.dragging()).toBeTrue();
    c.onDrop({ preventDefault: prevented, dataTransfer: { files: [new File([stlCube(12)], 'depose.stl')] } } as unknown as DragEvent);
    expect(c.dragging()).toBeFalse();
    expect(prevented).toHaveBeenCalledTimes(2);
    await wait(300);
    expect(c.fileName()).toBe('depose.stl');
    c.onDrop({ preventDefault: prevented } as unknown as DragEvent);     // dépôt sans fichier
    fixture.destroy();
  });

  it('signale un maillage ouvert, des parois fines ou une unité douteuse, sans bloquer le prix', async () => {
    const { fixture, c, quote } = await open();
    expect(c.warnings()).toEqual([]);                // rien de chargé
    c.loadDemo();
    await quote();
    expect(c.warnings()).toEqual([]);
    expect(fixture.nativeElement.querySelector('#mesh-warnings')).toBeNull();

    const holed = new Uint8Array(stlCube(30)).slice(0, 84 + 11 * 50);     // un triangle en moins
    new DataView(holed.buffer).setUint32(80, 11, true);
    await c.openFile(new File([holed], 'troue.stl'));
    expect(c.holes()).toBe(3);
    expect(c.warnings().length).toBe(1);
    await quote();
    expect(fixture.nativeElement.querySelector('#mesh-warnings').textContent).toContain('arêtes ouvertes : 3');
    expect(c.estimate()).not.toBeNull();             // prévenu, pas bloqué

    await c.openFile(new File([stlCube(1)], 'mini.stl'));
    expect(c.holes()).toBe(0);
    expect(c.warnings().map((w) => w.split(' ')[0])).toEqual(['Parois', 'Pièce']);
    c.setUnit(event('in'));
    expect(c.dims()).toBe('25,4 × 25,4 × 25,4 mm');
    expect(c.warnings()).toEqual([]);
    c.setUnit(event('cm'));
    expect(c.dims()).toBe('10,0 × 10,0 × 10,0 mm');
    c.setUnit(event('toString'));                    // valeur inconnue : millimètres
    expect(c.unit()).toBe('mm');
    c.setUnit(event('cm'));
    await c.openFile(new File([stlCube(30)], 'suivant.stl'));
    expect(c.unit()).withContext('un nouveau fichier repart en millimètres').toBe('mm');

    c.holes.set(null);                               // fichier trop détaillé pour être contrôlé
    expect(c.warnings()).toEqual(['Fichier très détaillé : la fermeture du maillage n’a pas pu être contrôlée.']);
    fixture.destroy();
  });

  it('affiche un message générique si la lecture échoue sans explication', async () => {
    const { fixture, c } = await open();
    const odd = new File(['x'], 'etrange.stl');
    spyOn(odd, 'arrayBuffer').and.returnValue(Promise.reject('pas une Error'));
    await c.openFile(odd);
    expect(c.loadError()).toBe('Lecture impossible.');
    fixture.destroy();
  });

  it('fonctionne avec un catalogue vide ou sans couleur connue', async () => {
    const context = setup(HomeComponent);
    context.fixture.detectChanges();
    flushConfig(context.http, { ...CONFIG, materials: [], qualities: [], colors: [] });
    context.fixture.detectChanges();
    const c = context.fixture.componentInstance;
    expect([c.material(), c.quality(), c.color()]).toEqual(['', '', '']);
    c.loadDemo();                                    // couleur par défaut de la visionneuse
    TestBed.flushEffects();
    await wait(400);
    context.http.expectNone('api/quotes/print');     // pas de matière : pas de devis
    expect(c.bed()).toEqual([256, 256, 256]);
    context.fixture.destroy();
  });
});

// ── Suivi de commande ──────────────────────────────────────────────────────
describe('page de suivi', () => {
  const TRACKING = {
    number: 'ABCDEF12', status: 'shipped', label: 'Expédiée', createdAt: '2026-11-26T10:30:00Z', lines: QUOTE.lines,
    totalCents: 980, currency: 'EUR', trackingNumber: '6A123',
    history: [{ status: 'pending_payment', label: 'En attente de paiement', at: '2026-11-26T10:30:00Z' },
              { status: 'shipped', label: 'Expédiée', at: '2026-11-27T10:30:00Z' }],
  };

  function show(token: string) {
    const context = setup(SuiviComponent);
    flushConfig(context.http);
    context.fixture.componentRef.setInput('token', token);
    context.fixture.detectChanges();
    return context;
  }

  it('affiche l’état, l’historique, les lignes et le total, sans donnée personnelle', () => {
    const { fixture, http } = show('jeton-de-suivi-0000');
    expect(text(fixture, 'main')).toContain('Chargement');
    http.expectOne('api/track/jeton-de-suivi-0000').flush(TRACKING);
    fixture.detectChanges();
    expect(text(fixture, 'h1')).toBe('Commande ABCDEF12');
    expect(text(fixture, '#tracking-status')).toBe('Expédiée');
    expect(text(fixture, '#tracking-number')).toBe('6A123');
    expect(all(fixture, '#tracking-history li').length).toBe(2);
    expect(text(fixture, '#tracking-total')).toContain('9,80');
    expect(text(fixture, '.suivi-lines')).toContain('2 × Crochet mural');
  });

  it('sans numéro de transporteur, n’en affiche pas', () => {
    const { fixture, http } = show('jeton');
    http.expectOne('api/track/jeton').flush({ ...TRACKING, trackingNumber: '' });
    fixture.detectChanges();
    expect(all(fixture, '#tracking-number').length).toBe(0);
  });

  it('explique un lien de suivi non valable', () => {
    const { fixture, http } = show('inconnu');
    http.expectOne('api/track/inconnu').flush({ error: 'Introuvable' }, { status: 404, statusText: 'x' });
    fixture.detectChanges();
    expect(text(fixture, '#tracking-missing')).toContain('pas valable');
  });

  it('est atteinte par l’adresse /suivi/<jeton>', async () => {
    localStorage.clear();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [...httpTesting(), provideRouter(routes, withComponentInputBinding())] });
    const harness = await RouterTestingHarness.create();
    const http = TestBed.inject(HttpTestingController);
    flushConfig(http);
    const page = await harness.navigateByUrl('/suivi/jeton-par-adresse', SuiviComponent);
    expect(page.token()).toBe('jeton-par-adresse');
    http.expectOne('api/track/jeton-par-adresse').flush(TRACKING);
  });
});

// ── Livraison, TVA, paiement dans le panier ────────────────────────────────
describe('panier : livraison, TVA et paiement', () => {
  const SHIPPED = { ...QUOTE, deliveryMode: 'shipping', shippingCents: 690, totalCents: 1670,
    vat: { mode: 'rate', rate: 20, htCents: 1392, vatCents: 278, ttcCents: 1670, mention: '' } };

  function drawer(config: AppConfig = CONFIG) {
    const context = setup(CartDrawerComponent);
    flushConfig(context.http, config);
    return { ...context, el: context.fixture.nativeElement as HTMLElement };
  }

  it('propose retrait et envoi, demande l’adresse pour un envoi et détaille la TVA', async () => {
    const { fixture, http, cart, el } = drawer({ ...CONFIG, sale: { ...CONFIG.sale, freeShippingOverCents: 5000 } });
    cart.add(ITEM);
    await wait(450);
    http.expectOne('api/orders/quote').flush(QUOTE);
    fixture.detectChanges();
    expect(all(fixture, '#delivery input').length).toBe(2);
    expect(text(fixture, '#delivery')).toContain('offert dès 50,00');
    expect(all(fixture, '#address').length).toBe(0);
    expect(text(fixture, '.cart-vat-mention')).toContain('293 B');
    expect(all(fixture, '.cart-shipping').length).toBe(0);

    const shipping = el.querySelector<HTMLInputElement>('#delivery input[value="shipping"]')!;
    shipping.checked = true;
    shipping.dispatchEvent(new Event('change'));
    fixture.detectChanges();
    expect(cart.delivery()).toBe('shipping');
    await wait(450);
    http.expectOne('api/orders/quote').flush(SHIPPED);
    fixture.detectChanges();
    expect(text(fixture, '.cart-shipping')).toContain('6,90');
    expect(text(fixture, '.cart-lead')).toContain('3 jours ouvrés');
    expect(el.querySelector('.contact-note a')!.getAttribute('href')).toBe('/confidentialite');
    expect(text(fixture, '.cart-vat')).toContain('TVA 20 %');
    expect(text(fixture, '.cart-vat')).toContain('2,78');
    const type = (selector: string, value: string) => {
      const field = el.querySelector<HTMLInputElement>(selector)!;
      field.value = value;
      field.dispatchEvent(new Event('input'));
      fixture.detectChanges();
    };
    type('#order-email', 'camille@exemple.fr');
    const checkout = el.querySelector<HTMLButtonElement>('.checkout')!;
    expect(checkout.disabled).withContext('adresse manquante').toBeTrue();
    type('.ship-name', 'Camille');
    type('.ship-line1', '12 rue des Lilas');
    type('.ship-line2', 'Bât. B');
    type('.ship-postcode', '75011');
    type('.ship-city', 'Paris');
    expect(checkout.disabled).toBeFalse();
    cart.deliveryChoice.set('pickup');
    await wait(450);
    http.expectOne('api/orders/quote').flush(QUOTE);
    cart.deliveryChoice.set('shipping');
    await wait(450);
    http.expectOne('api/orders/quote').flush({ ...SHIPPED, shippingCents: 0 });   // envoi offert
    fixture.detectChanges();
    expect(text(fixture, '.cart-shipping')).toContain('offert');

    const pickup = el.querySelector<HTMLInputElement>('#delivery input[value="pickup"]')!;
    pickup.checked = true;
    pickup.dispatchEvent(new Event('change'));
    expect(cart.delivery()).toBe('pickup');
    await wait(450);
    http.match(() => true);
  });

  it('propose de payer en ligne quand l’atelier l’a activé', async () => {
    const { fixture, http, cart, el } = drawer({ ...CONFIG, sale: { ...CONFIG.sale, paymentEnabled: true, pickup: false } });
    cart.add(ITEM);
    fixture.detectChanges();
    expect(all(fixture, '#delivery input').length).toBe(1);               // seul l'envoi est proposé
    await wait(450);
    http.match(() => true);
    cart.items.set([]);
    cart.placed.set({ ...QUOTE, id: 'abcdef12-0000', status: 'pending_payment', trackingToken: 'jeton' } as never);
    fixture.detectChanges();
    const go = spyOn(NAVIGATE, 'to');
    el.querySelector<HTMLButtonElement>('.pay')!.click();
    http.expectOne('api/orders/abcdef12-0000/pay').flush({ url: 'https://paiement.example/x' });
    expect(go).toHaveBeenCalledWith('https://paiement.example/x');
  });

  it('dit que l’atelier contactera le client sans paiement en ligne', () => {
    const early = setup(CartDrawerComponent);                     // catalogue pas encore reçu
    early.cart.add(ITEM);
    early.fixture.detectChanges();
    expect(all(early.fixture, '#delivery').length).toBe(0);
    const { fixture, cart } = drawer();
    cart.placed.set({ ...QUOTE, id: 'abcdef12-0000', status: 'pending_payment', trackingToken: 'jeton' } as never);
    fixture.detectChanges();
    expect(text(fixture, '.cart-msg.ok')).toContain('l’atelier vous contacte');
    expect(all(fixture, '.pay').length).toBe(0);
  });
});

// ── Suivi : paiement et facture ────────────────────────────────────────────
describe('page de suivi : paiement et facture', () => {
  const BASE = {
    number: 'ABCDEF12', status: 'pending_payment', label: 'En attente de paiement', createdAt: '2026-11-26T10:30:00Z',
    lines: QUOTE.lines, totalCents: 1670, currency: 'EUR', trackingNumber: '', history: [],
    deliveryMode: 'shipping', shippingCents: 690, vatCents: 278, invoice: false, canPay: true,
  };

  function show(paiement = '') {
    const context = setup(SuiviComponent);
    flushConfig(context.http);
    context.fixture.componentRef.setInput('token', 'jeton');
    context.fixture.componentRef.setInput('paiement', paiement);
    context.fixture.detectChanges();
    return { ...context, el: context.fixture.nativeElement as HTMLElement };
  }

  it('propose de payer, et explique un échec', () => {
    const { fixture, http, el } = show();
    http.expectOne('api/track/jeton').flush(BASE);
    fixture.detectChanges();
    expect(text(fixture, 'main')).toContain('Envoi : 6,90');
    expect(text(fixture, '#tracking-total')).toContain('16,70');
    expect(text(fixture, 'main')).toContain('dont TVA 2,78');
    expect(all(fixture, '#invoice-link').length).toBe(0);
    const go = spyOn(NAVIGATE, 'to');
    el.querySelector<HTMLButtonElement>('#pay-now')!.click();
    http.expectOne('api/track/jeton/pay').flush({ url: 'https://paiement.example/y' });
    expect(go).toHaveBeenCalledWith('https://paiement.example/y');
    fixture.componentInstance.paying.set(false);
    fixture.componentInstance.pay();
    http.expectOne('api/track/jeton/pay').flush({}, { status: 502, statusText: 'x' });
    fixture.detectChanges();
    expect(text(fixture, '#pay-error')).toContain('indisponible');
  });

  it('explique pourquoi le paiement n’est pas encore ouvert (prix de la pièce en vérification)', () => {
    const held = show();
    held.http.expectOne('api/track/jeton').flush({ ...BASE, canPay: false, payNote: 'Le prix de votre pièce est en cours de vérification.' });
    held.fixture.detectChanges();
    expect(all(held.fixture, '#pay-now').length).toBe(0);
    expect(text(held.fixture, '#pay-note')).toContain('en cours de vérification');
    const open = show();
    open.http.expectOne('api/track/jeton').flush(BASE);
    open.fixture.detectChanges();
    expect(all(open.fixture, '#pay-note').length).toBe(0);
  });

  it('au retour du paiement, attend la confirmation, puis montre la facture', () => {
    const waiting = show('ok');
    waiting.http.expectOne('api/track/jeton').flush(BASE);
    waiting.fixture.detectChanges();
    expect(text(waiting.fixture, '#payment-pending')).toContain('confirmation arrive');

    const paid = show('ok');
    paid.http.expectOne('api/track/jeton').flush({ ...BASE, status: 'paid', label: 'Payée', canPay: false, invoice: true,
      deliveryMode: 'pickup', shippingCents: 0, vatCents: 0 });
    paid.fixture.detectChanges();
    expect(all(paid.fixture, '#payment-pending').length).toBe(0);
    expect(all(paid.fixture, '#pay-now').length).toBe(0);
    expect(paid.el.querySelector('#invoice-link')!.getAttribute('href')).toBe('/facture/jeton');
    expect(text(paid.fixture, 'main')).toContain('Retrait à l’atelier');
    expect(text(paid.fixture, 'main')).not.toContain('dont TVA');

    const free = show();
    free.http.expectOne('api/track/jeton').flush({ ...BASE, shippingCents: 0 });
    free.fixture.detectChanges();
    expect(text(free.fixture, 'main')).toContain('Envoi : offert');
  });

  it('signale un paiement abandonné', () => {
    const { fixture, http } = show('annule');
    http.expectOne('api/track/jeton').flush(BASE);
    fixture.detectChanges();
    expect(text(fixture, '#payment-cancelled')).toContain('abandonné');
  });
});

describe('facture', () => {
  const INVOICE = {
    number: 'F2026-000001', date: '2026-11-27T10:00:00Z', order: 'ABCDEF12',
    seller: { name: 'Atelier Exemple', address: '1 place du Marché\n69000 Lyon', siret: '12345678900011', vatNumber: 'FR12345678901' },
    customer: { name: 'Camille Martin', address: '12 rue des Lilas\n75011 Paris\nFR', siret: '', vatNumber: '' },
    lines: [{ ...QUOTE.lines[0] }, { type: 'print', name: 'potence.stl', details: 'PLA', qty: 1, unitCents: 900, feeCents: 300, totalCents: 1200, verified: false }],
    deliveryMode: 'shipping', shippingCents: 690,
    vat: { mode: 'rate', rate: 20, htCents: 2392, vatCents: 478, ttcCents: 2870, mention: '' }, totalCents: 2870, currency: 'EUR',
  };

  function show() {
    const context = setup(FactureComponent);
    flushConfig(context.http);
    context.fixture.componentRef.setInput('token', 'jeton');
    context.fixture.detectChanges();
    return { ...context, el: context.fixture.nativeElement as HTMLElement };
  }

  it('présente une facture imprimable avec HT, TVA et TTC', () => {
    const { fixture, http, el } = show();
    expect(text(fixture, 'main')).toContain('Chargement');
    http.expectOne('api/invoice/jeton').flush(INVOICE);
    fixture.detectChanges();
    expect(text(fixture, '#invoice-number')).toBe('F2026-000001');
    expect(text(fixture, '.facture-seller')).toContain('SIRET 12345678900011');
    expect(text(fixture, '.facture-seller')).toContain('FR12345678901');
    expect(text(fixture, '.facture-customer')).toContain('Camille Martin');
    expect(all(fixture, '.facture-lines tbody tr').length).toBe(3);      // 2 lignes + l'envoi
    expect(text(fixture, '.facture-lines')).toContain('de préparation');
    expect(text(fixture, '#invoice-totals')).toContain('Total HT');
    expect(text(fixture, '#invoice-totals')).toContain('TVA 20 %');
    expect(all(fixture, '#vat-mention').length).toBe(0);
    expect(fixture.componentInstance.date('2026-11-27T10:00:00Z')).toMatch(/27\/11\/2026/);
    const print = spyOn(PRINTER, 'print');
    el.querySelector<HTMLButtonElement>('#print-invoice')!.click();
    expect(print).toHaveBeenCalled();
  });

  it('en franchise, porte la mention et pas de TVA ; signale un vendeur à compléter', () => {
    const { fixture, http } = show();
    http.expectOne('api/invoice/jeton').flush({ ...INVOICE, deliveryMode: 'pickup',
      seller: { name: '', address: '', siret: '', vatNumber: '' },
      vat: { mode: 'franchise', rate: 0, htCents: 2180, vatCents: 0, ttcCents: 2180, mention: 'TVA non applicable, art. 293 B du CGI' } });
    fixture.detectChanges();
    expect(text(fixture, '#vat-mention')).toBe('TVA non applicable, art. 293 B du CGI');
    expect(text(fixture, '#invoice-totals')).not.toContain('HT');
    expect(text(fixture, '#seller-missing')).toContain('à compléter');
    expect(all(fixture, '.facture-lines tbody tr').length).toBe(2);
  });

  it('explique l’absence de facture', () => {
    const { fixture, http } = show();
    http.expectOne('api/invoice/jeton').flush({ error: 'x' }, { status: 404, statusText: 'x' });
    fixture.detectChanges();
    expect(text(fixture, '#invoice-missing')).toContain('émise quand la commande est payée');
  });

  it('est atteinte par l’adresse /facture/<jeton>', async () => {
    localStorage.clear();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [...httpTesting(), provideRouter(routes, withComponentInputBinding())] });
    const harness = await RouterTestingHarness.create();
    flushConfig(TestBed.inject(HttpTestingController));
    const page = await harness.navigateByUrl('/facture/jeton-x', FactureComponent);
    expect(page.token()).toBe('jeton-x');
    const print = spyOn(window, 'print');
    PRINTER.print();
    expect(print).toHaveBeenCalled();
  });
});

// ── Pages légales ──────────────────────────────────────────────────────────
describe('pages légales', () => {
  function show(slug: string) {
    const context = setup(LegalComponent);
    flushConfig(context.http);
    context.fixture.componentRef.setInput('slug', slug);
    context.fixture.detectChanges();
    return context;
  }

  it('montre le texte du gérant', () => {
    const { fixture, http } = show('cgv');
    expect(text(fixture, 'main')).toContain('Chargement');
    http.expectOne('api/pages/cgv').flush({ slug: 'cgv', title: 'Conditions générales de vente', content: 'Article 1', complete: true, sections: [] });
    fixture.detectChanges();
    expect(text(fixture, 'h1')).toBe('Conditions générales de vente');
    expect(text(fixture, '#legal-content')).toBe('Article 1');
    expect(all(fixture, '#legal-todo').length).toBe(0);
  });

  it('sans texte, montre un gabarit clairement « à compléter »', () => {
    const { fixture, http } = show('mentions-legales');
    http.expectOne('api/pages/mentions-legales').flush({ slug: 'mentions-legales', title: 'Mentions légales', content: '', complete: false,
      sections: ['Éditeur du site', 'Hébergeur'] });
    fixture.detectChanges();
    expect(text(fixture, '#legal-todo')).toContain('à compléter');
    expect(all(fixture, '.legal-sections li').map((li) => li.textContent!.trim())).toEqual(['Éditeur du site — à compléter', 'Hébergeur — à compléter']);
  });

  it('signale une page indisponible', () => {
    const { fixture, http } = show('cgv');
    http.expectOne('api/pages/cgv').flush({}, { status: 500, statusText: 'x' });
    fixture.detectChanges();
    expect(text(fixture, '#legal-error')).toContain('indisponible');
  });

  it('chaque adresse légale ouvre sa page', async () => {
    localStorage.clear();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [...httpTesting(), provideRouter(routes, withComponentInputBinding())] });
    const harness = await RouterTestingHarness.create();
    const http = TestBed.inject(HttpTestingController);
    flushConfig(http);
    for (const slug of ['mentions-legales', 'cgv', 'confidentialite']) {
      const page = await harness.navigateByUrl('/' + slug, LegalComponent);
      expect(page.slug()).toBe(slug);
      http.expectOne(`api/pages/${slug}`).flush({ slug, title: slug, content: 'x', complete: true, sections: [] });
    }
  });
});

// ── Référencement ──────────────────────────────────────────────────────────
describe('référencement', () => {
  it('décrit l’atelier et les produits avec les réglages du gérant, sans rien inventer', () => {
    expect(structuredData('/', 'https://a.fr', null)).toBeNull();
    expect(structuredData('/', 'https://a.fr', CONFIG)).withContext('sans raison sociale, pas de LocalBusiness').toBeNull();
    const site = { ...CONFIG.site, sellerName: 'Atelier Exemple', contactEmail: 'a@b.fr', contactPhone: '01', contactAddress: 'Lyon' };
    expect(structuredData('/', 'https://a.fr', { ...CONFIG, site })).toEqual({ '@context': 'https://schema.org', '@type': 'LocalBusiness',
      name: 'Atelier Exemple', url: 'https://a.fr/', email: 'a@b.fr', telephone: '01', address: 'Lyon' });
    expect(structuredData('/', 'https://a.fr', { ...CONFIG, site: { ...CONFIG.site, sellerName: 'X' } }))
      .toEqual({ '@context': 'https://schema.org', '@type': 'LocalBusiness', name: 'X', url: 'https://a.fr/' });
    const list = structuredData('/boutique', 'https://a.fr', CONFIG) as { itemListElement: { item: { offers: { price: string } } }[] };
    expect(list.itemListElement.length).toBe(3);
    expect(list.itemListElement[0].item.offers.price).toBe('4.90');
    expect(structuredData('/boutique', 'https://a.fr', { ...CONFIG, products: [] })).toBeNull();
    expect(structuredData('/admin', 'https://a.fr', CONFIG)).toBeNull();
  });

  it('exclut de l’indexation le suivi, la facture et l’administration, et pose les balises de partage', async () => {
    localStorage.clear();
    TestBed.resetTestingModule();
    TestBed.configureTestingModule({ providers: [...httpTesting(), provideRouter(routes, withComponentInputBinding())] });
    const harness = await RouterTestingHarness.create();
    const http = TestBed.inject(HttpTestingController);
    TestBed.inject(SeoService);
    flushConfig(http);
    const meta = (selector: string) => document.head.querySelector<HTMLMetaElement>(`meta[${selector}]`)?.content ?? null;
    await harness.navigateByUrl('/boutique');
    TestBed.flushEffects();
    expect(meta('name="robots"')).toBeNull();
    expect(meta('name="description"')).toContain('Objets imprimés');
    expect(meta('property="og:url"')).toBe(location.origin + '/boutique');
    expect(document.getElementById('donnees-structurees')!.getAttribute('type')).toBe('application/ld+json');
    await harness.navigateByUrl('/suivi/jeton-de-test');
    TestBed.flushEffects();
    expect(meta('name="robots"')).toBe('noindex, nofollow');
    expect(document.getElementById('donnees-structurees')).toBeNull();
    await harness.navigateByUrl('/cgv');
    TestBed.flushEffects();
    expect(meta('name="robots"')).toBeNull();
    http.match(() => true);
  });
});
