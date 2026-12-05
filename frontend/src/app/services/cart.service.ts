import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, effect, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Subject, catchError, debounceTime, map, of, switchMap } from 'rxjs';
import { Address, Delivery, DeliveryMode, OrderCreated, OrderItem, OrderQuote } from '../core/models';
import { ApiService } from './api.service';

/** Une ligne de panier : ce que le client veut, sans aucun prix. */
export interface CartItem {
  key: string;        // identifie la référence : deux ajouts identiques fusionnent
  name: string;
  details: string;
  order: OrderItem;   // la demande telle qu'elle partira au serveur (qty tenue à jour)
}

/** Où en est l'envoi du fichier d'une ligne « impression » après la commande. */
export type UploadState = 'sending' | 'sent' | 'failed' | 'missing';
export interface Upload { name: string; state: UploadState }

const KEY = 'atelier3d.cart.v2';
const EMPTY_ADDRESS: Address = { name: '', line1: '', line2: '', postcode: '', city: '', country: 'FR' };

/** Ouvre une adresse (le paiement hébergé). « target » est remplaçable dans les tests. */
export const NAVIGATE = {
  target: location as Pick<Location, 'assign'>,
  to(url: string): void { this.target.assign(url); },
};
export const MAX_ITEMS = 50;
export const MAX_QTY = 500;
/** Même contrôle de forme que le serveur (backend/app/schemas.py) : il aura de toute façon le dernier mot. */
const EMAIL = /^[^@\s<>"',;]+@[^@\s<>"',;]+\.[^@\s<>"',;.]{2,}$/;

const isObject = (v: unknown): v is Record<string, unknown> => v !== null && typeof v === 'object' && !Array.isArray(v);

/** Ne garde que les lignes bien formées : le stockage du navigateur est modifiable par l'utilisateur. */
export function sanitizeItems(value: unknown): CartItem[] {
  if (!Array.isArray(value)) return [];
  return value
    .filter((i): i is CartItem => {
      if (!isObject(i) || !isObject(i['order'])) return false;
      const o = i['order'];
      return (
        typeof i['key'] === 'string' && i['key'].length <= 600 &&
        typeof i['name'] === 'string' && i['name'].length > 0 && i['name'].length <= 255 &&
        (o['type'] === 'product' || o['type'] === 'print') &&
        Number.isInteger(o['qty']) && (o['qty'] as number) >= 1 && (o['qty'] as number) <= MAX_QTY
      );
    })
    .slice(0, MAX_ITEMS)
    .map((i) => ({ key: i.key, name: i.name, details: typeof i.details === 'string' ? i.details.slice(0, 300) : '', order: i.order }));
}

/** Ajoute une ligne (même clé = quantités additionnées, plafonnées). Fonction pure. */
export function mergeItem(items: CartItem[], item: CartItem): CartItem[] {
  const index = items.findIndex((i) => i.key === item.key);
  if (index < 0) return items.length < MAX_ITEMS ? [...items, item] : items;
  const qty = Math.min(MAX_QTY, items[index].order.qty + item.order.qty);
  return items.map((i, k) => (k === index ? { ...i, order: { ...i.order, qty } } : i));
}

@Injectable({ providedIn: 'root' })
export class CartService {
  private api = inject(ApiService);

  readonly items = signal<CartItem[]>(this.load());
  readonly open = signal(false);
  /** Contenu du panier tel qu'il part au serveur : sert aussi à reconnaître à quel panier répond un prix. */
  private readonly orders = computed(() => this.items().map((i) => i.order));
  /** Mode choisi par le client ; si l'atelier ne le propose pas, l'autre s'applique. */
  readonly deliveryChoice = signal<DeliveryMode>('pickup');
  readonly delivery = computed<DeliveryMode>(() => {
    const sale = this.api.config()?.sale;
    if (sale && !(this.deliveryChoice() === 'pickup' ? sale.pickup : sale.shipping)) return this.deliveryChoice() === 'pickup' ? 'shipping' : 'pickup';
    return this.deliveryChoice();
  });
  /** Adresse de livraison : en mémoire seulement, jamais dans le stockage du navigateur. */
  readonly address = signal<Address>({ ...EMPTY_ADDRESS });
  readonly addressValid = computed(() => {
    const a = this.address();
    return [a.name, a.line1, a.city].every((v) => v.trim()) && /^[A-Za-z0-9 -]{2,16}$/.test(a.postcode.trim());
  });
  readonly paying = signal(false);
  private readonly ordersKey = computed(() => JSON.stringify([this.orders(), this.delivery()]));
  /** Dernier chiffrage reçu, avec le panier auquel il correspond. */
  private readonly answer = signal<{ key: string; quote: OrderQuote | null }>({ key: '[]', quote: null });
  /**
   * Prix du panier calculés par le serveur ; null tant que le serveur n'a pas répondu pour le panier
   * ACTUEL. Calculé (et non remis à zéro après coup) : dès qu'une ligne change, l'ancien total
   * disparaît et la commande ne peut pas partir sur un prix périmé.
   */
  readonly quote = computed(() => (this.answer().key === this.ordersKey() ? this.answer().quote : null));
  readonly error = signal('');
  readonly placed = signal<OrderCreated | null>(null);
  readonly busy = signal(false);
  readonly count = computed(() => this.items().reduce((n, i) => n + i.order.qty, 0));
  /** Coordonnées saisies au moment de commander. Gardées en mémoire seulement, jamais dans le navigateur. */
  readonly email = signal('');
  readonly name = signal('');
  readonly emailValid = computed(() => EMAIL.test(this.email().trim()));
  /**
   * Fichiers 3D d'origine des lignes « impression », par clé de ligne. En mémoire seulement : un
   * rechargement de la page les perd, et la ligne part alors sans fichier (l'atelier le demandera).
   */
  readonly files = signal<ReadonlyMap<string, File>>(new Map());
  /** Envoi des fichiers de la dernière commande, ligne par ligne. */
  readonly uploads = signal<Upload[]>([]);

  private requote$ = new Subject<{ key: string; items: OrderItem[]; mode: DeliveryMode }>();

  constructor() {
    // Les prix affichés viennent toujours du serveur. debounce : un clic répété sur « + » ne
    // déclenche qu'un appel ; switchMap : une réponse en retard n'écrase jamais une plus récente.
    this.requote$
      .pipe(
        debounceTime(150),
        switchMap(({ key, items, mode }) =>
          (items.length ? this.api.quoteOrder(items, mode).pipe(catchError((e) => of(this.fail(e)))) : of(null))
            .pipe(map((quote) => ({ key, quote })))),
        // Aucun minuteur ne survit à l'application (en test, chaque essai la détruit).
        takeUntilDestroyed(),
      )
      .subscribe((answer) => this.answer.set(answer));

    effect(() => {
      const items = this.items();
      try {
        localStorage.setItem(KEY, JSON.stringify(items));
      } catch { /* stockage indisponible : le panier vit en mémoire pour cette page */ }
      this.requote$.next({ key: this.ordersKey(), items: this.orders(), mode: this.delivery() });
    });

    // Panier modifié dans un autre onglet : on se resynchronise.
    window.addEventListener('storage', (e) => e.key === KEY && this.items.set(this.load()));
  }

  add(item: CartItem, file?: File): void {
    this.placed.set(null);
    this.uploads.set([]);
    this.error.set('');
    if (file) this.files.update((files) => new Map(files).set(item.key, file));
    this.items.update((items) => mergeItem(items, item));
    this.open.set(true);
  }

  setQty(index: number, qty: number): void {
    const bounded = Math.min(MAX_QTY, Math.max(1, Math.floor(qty)));
    this.error.set('');
    this.items.update((items) => items.map((i, k) => (k === index ? { ...i, order: { ...i.order, qty: bounded } } : i)));
  }

  remove(index: number): void {
    this.error.set('');
    const key = this.items()[index].key;
    this.files.update((files) => { const kept = new Map(files); kept.delete(key); return kept; });
    this.items.update((items) => items.filter((_, k) => k !== index));
  }

  /** Ligne « impression » dont le fichier n'est plus en mémoire (page rechargée). */
  missingFile(item: CartItem): boolean {
    return item.order.type === 'print' && !this.files().has(item.key);
  }

  checkout(): void {
    if (this.busy() || !this.items().length) return;
    if (!this.emailValid()) {
      this.error.set('Indiquez une adresse e-mail valide pour que nous puissions vous recontacter.');
      return;
    }
    const mode = this.delivery();
    if (mode === 'shipping' && !this.addressValid()) {
      this.error.set('Indiquez l’adresse de livraison (nom, adresse, code postal, ville).');
      return;
    }
    const a = this.address();
    const delivery: Delivery = mode === 'shipping'
      ? { mode, address: { name: a.name.trim(), line1: a.line1.trim(), line2: a.line2.trim(), postcode: a.postcode.trim(), city: a.city.trim(), country: a.country } }
      : { mode };
    this.busy.set(true);
    this.error.set('');
    const contact = { email: this.email().trim(), name: this.name().trim().slice(0, 120) };
    const items = this.items(), files = this.files();
    this.api.createOrder(this.orders(), contact, delivery).subscribe({
      next: (order) => {
        this.busy.set(false);
        this.items.set([]);
        this.files.set(new Map());
        this.placed.set(order);
        this.address.set({ ...EMPTY_ADDRESS });
        this.sendFiles(order, items, files);
      },
      error: (e) => {
        this.busy.set(false);
        this.fail(e);
      },
    });
  }

  setAddress(field: keyof Address, value: string): void {
    this.address.update((a) => ({ ...a, [field]: value }));
  }

  /** Part vers la page de paiement du prestataire. La commande ne passe « payée » que sur sa notification signée. */
  pay(): void {
    const order = this.placed();
    if (!order || this.paying()) return;
    this.paying.set(true);
    this.error.set('');
    this.api.pay(order.id, order.trackingToken).subscribe({
      next: ({ url }) => NAVIGATE.to(url),
      error: (e) => { this.paying.set(false); this.fail(e); },
    });
  }

  /**
   * Envoie, l'un après l'autre, le fichier de chaque ligne « impression ». La commande est déjà
   * enregistrée : un échec ici ne l'annule pas, il est seulement signalé ligne par ligne.
   */
  private sendFiles(order: OrderCreated, items: CartItem[], files: ReadonlyMap<string, File>): void {
    const pending = items.flatMap((item, index) =>
      item.order.type === 'print' ? [{ index, name: item.name, file: files.get(item.key) }] : []);
    this.uploads.set(pending.map((p) => ({ name: p.name, state: p.file && order.uploadToken ? 'sending' : 'missing' })));
    const mark = (k: number, state: UploadState) =>
      this.uploads.update((list) => list.map((u, i) => (i === k ? { ...u, state } : u)));
    const next = (k: number): void => {
      const p = pending[k];
      if (!p) return;
      if (!p.file || !order.uploadToken) return next(k + 1);
      this.api.uploadFile(order.id, p.index, order.uploadToken, p.file).subscribe({
        next: () => { mark(k, 'sent'); next(k + 1); },
        error: () => { mark(k, 'failed'); next(k + 1); },
      });
    };
    next(0);
  }

  private fail(e: unknown): null {
    const status = e instanceof HttpErrorResponse ? e.status : 0;
    const message = e instanceof HttpErrorResponse && typeof e.error?.error === 'string' ? e.error.error : '';
    this.error.set(status === 0 ? 'Serveur injoignable. Réessayez dans un instant.' : message || 'Commande refusée.');
    return null;
  }

  private load(): CartItem[] {
    try {
      return sanitizeItems(JSON.parse(localStorage.getItem(KEY) ?? 'null'));
    } catch {
      return [];
    }
  }
}
