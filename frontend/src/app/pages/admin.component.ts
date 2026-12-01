import { HttpErrorResponse } from '@angular/common/http';
import { NgTemplateOutlet } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { Observable } from 'rxjs';
import { KINDS, KindDef, centsToEuros, emptyItem, errorMessage, eurosToCents, slugify, toBody, toNumber } from '../core/admin-fields';
import { euro } from '../core/format';
import { AdminAccount, AdminContent, Check, AdminItem, AdminOrder, AdminOrders, AdminPhoto, AdminPricing, AdminPrinter, AdminService, AdminShop, AdminState } from '../services/admin.service';
import { ApiService } from '../services/api.service';

type Tab = 'pricing' | 'printer' | 'shop' | 'vitrine' | 'launch' | 'orders' | 'account' | KindDef['kind'];
const MIN_PASSWORD = 12;
const PRICING_FIELDS: { key: keyof AdminPricing; id: string; label: string; hint: string }[] = [
  { key: 'machineHourlyCents', id: 'p-machine', label: 'Heure machine (€)', hint: 'Facturée au temps d’impression estimé.' },
  { key: 'setupFeeCents', id: 'p-setup', label: 'Préparation (€)', hint: 'Une fois par référence commandée.' },
  { key: 'supportRemovalFeeCents', id: 'p-support', label: 'Retrait des supports (€)', hint: 'Par pièce imprimée avec supports.' },
  { key: 'minUnitCents', id: 'p-min', label: 'Prix minimum par pièce (€)', hint: 'Plancher appliqué avant remise.' },
];
/** Réglages de la machine : bornes identiques à celles que le serveur vérifie. */
const PRINTER_FIELDS: { key: keyof AdminPrinter; id: string; label: string; hint: string; min: number; max: number; step: number }[] = [
  { key: 'bedX', id: 'm-bed-x', label: 'Plateau : largeur (mm)', hint: 'Volume utile, axe X.', min: 50, max: 1000, step: 1 },
  { key: 'bedY', id: 'm-bed-y', label: 'Plateau : profondeur (mm)', hint: 'Volume utile, axe Y.', min: 50, max: 1000, step: 1 },
  { key: 'bedZ', id: 'm-bed-z', label: 'Hauteur maximale (mm)', hint: 'Volume utile, axe Z.', min: 50, max: 1000, step: 1 },
  { key: 'lineWidth', id: 'm-line', label: 'Largeur d’extrusion (mm)', hint: 'En général un peu plus que la buse.', min: 0.1, max: 2, step: 0.01 },
  { key: 'walls', id: 'm-walls', label: 'Nombre de périmètres', hint: 'Parois pleines autour de la pièce.', min: 1, max: 20, step: 1 },
  { key: 'avgSpeed', id: 'm-speed', label: 'Vitesse moyenne réelle (mm/s)', hint: 'Accélérations comprises, pas la vitesse maximale.', min: 5, max: 1000, step: 1 },
  { key: 'layerOverhead', id: 'm-layer', label: 'Temps perdu par couche (s)', hint: 'Changement de couche, déplacements.', min: 0, max: 120, step: 0.5 },
  { key: 'warmup', id: 'm-warmup', label: 'Chauffe et calibration (s)', hint: 'Une fois par impression.', min: 0, max: 7200, step: 10 },
  { key: 'supportDensity', id: 'm-support', label: 'Densité des supports', hint: 'Part pleine de l’enveloppe des supports (0,15 = 15 %).', min: 0.01, max: 1, step: 0.01 },
  { key: 'priceTolerance', id: 'm-tolerance', label: 'Écart toléré (%)', hint: 'Au-delà, entre l’estimation et le prix du tranchage, la commande est marquée « prix à confirmer ».', min: 0, max: 100, step: 1 },
  { key: 'timeFactor', id: 'm-time', label: 'Correction de la durée', hint: 'Si vos impressions durent 20 % de plus que l’estimation, mettez 1,2.', min: 0.5, max: 3, step: 0.05 },
];

@Component({
  selector: 'app-admin',
  imports: [NgTemplateOutlet],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './admin.component.html',
})
export class AdminComponent {
  private admin = inject(AdminService);
  private api = inject(ApiService);
  euro = euro;
  centsToEuros = centsToEuros;
  kinds = KINDS;
  pricingFields = PRICING_FIELDS;
  printerFields = PRINTER_FIELDS;

  /** null : vérification en cours ; false : formulaire de connexion ; true : connecté. */
  authenticated = signal<boolean | null>(null);
  /** Compte connecté : identifiant, et s'il s'agit encore des identifiants de départ. */
  account = signal<AdminAccount | null>(null);
  unavailable = signal(false);
  busy = signal(false);
  message = signal<{ text: string; error: boolean } | null>(null);
  tab = signal<Tab>('pricing');
  state = signal<AdminState | null>(null);
  orders = signal<AdminOrders | null>(null);
  /** Liste de contrôle avant l'ouverture au public (onglet Mise en ligne). */
  checks = signal<Check[] | null>(null);
  remaining = computed(() => this.checks()?.filter((c) => !c.ok).length ?? 0);
  ready = computed(() => this.checks() !== null && this.remaining() === 0);
  /** Lignes en cours de création, une par type de catalogue. */
  drafts = signal<Record<string, AdminItem>>(Object.fromEntries(KINDS.map((k) => [k.kind, emptyItem(k)])));
  current = computed(() => KINDS.find((k) => k.kind === this.tab()) ?? null);

  constructor() {
    this.admin.session().subscribe({
      next: (account) => this.enter(account),
      error: (e: HttpErrorResponse) => {
        this.unavailable.set(e.status === 404);
        this.authenticated.set(false);
      },
    });
  }

  // ── Session ──
  login(event: Event, username: HTMLInputElement, password: HTMLInputElement): void {
    event.preventDefault();
    if (this.busy() || !username.value.trim() || !password.value) return;
    this.busy.set(true);
    this.admin.login(username.value.trim(), password.value).subscribe({
      next: () => {
        password.value = '';
        this.busy.set(false);
        this.message.set(null);
        this.admin.session().subscribe({ next: (account) => this.enter(account), error: (e) => this.fail(e) });
      },
      error: (e: HttpErrorResponse) => { password.value = ''; this.busy.set(false); this.fail(e); },
    });
  }

  // ── Compte ──
  /** Remplace identifiant et mot de passe. Les champs de mot de passe sont vidés dans tous les cas. */
  saveAccount(event: Event, username: HTMLInputElement, fresh: HTMLInputElement, confirm: HTMLInputElement, current: HTMLInputElement): void {
    event.preventDefault();
    const [name, newPassword, currentPassword] = [username.value.trim(), fresh.value, current.value];
    const problem =
      !currentPassword ? 'Saisissez votre mot de passe actuel pour confirmer.'
      : name.length < 3 ? 'L’identifiant doit faire au moins 3 caractères.'
      : newPassword && newPassword.length < MIN_PASSWORD ? `Le nouveau mot de passe doit faire au moins ${MIN_PASSWORD} caractères.`
      : newPassword !== confirm.value ? 'Les deux saisies du nouveau mot de passe diffèrent.'
      : '';
    if (problem) return this.message.set({ text: problem, error: true });
    this.run(
      this.admin.saveAccount({ currentPassword, username: name, ...(newPassword ? { newPassword } : {}) }),
      'Identifiants enregistrés. Utilisez-les à votre prochaine connexion.',
      (account) => this.account.set(account),
      () => { fresh.value = ''; confirm.value = ''; current.value = ''; },
    );
  }

  logout(): void {
    this.admin.logout().subscribe({ next: () => this.leave(), error: () => this.leave() });
  }

  private enter(account: AdminAccount): void {
    this.account.set(account);
    this.authenticated.set(true);
    this.reload();
  }

  private leave(): void {
    this.account.set(null);
    this.authenticated.set(false);
    this.state.set(null);
    this.orders.set(null);
  }

  private reload(): void {
    this.admin.state().subscribe({ next: (s) => this.state.set(s), error: (e) => this.fail(e) });
  }

  open(tab: Tab, keepMessage = false): void {
    this.tab.set(tab);
    if (!keepMessage) this.message.set(null);
    if (tab === 'orders') this.admin.orders(this.filter()).subscribe({ next: (o) => this.orders.set(o), error: (e) => this.fail(e) });
    if (tab === 'launch') this.admin.checklist().subscribe({ next: (c) => this.checks.set(c), error: (e) => this.fail(e) });
  }

  // ── Tarifs ──
  setPrice(key: keyof AdminPricing, text: string): void {
    const cents = eurosToCents(text);
    if (cents !== null) this.patchPricing({ [key]: cents });
  }

  setWaste(text: string): void {
    const percent = toNumber(text);
    if (percent !== null) this.patchPricing({ wasteFactor: Math.round((1 + percent / 100) * 1000) / 1000 });
  }

  wastePercent = computed(() => Math.round(((this.state()?.pricing.wasteFactor ?? 1) - 1) * 1000) / 10);

  setTier(index: number, field: 'minQty' | 'rate', text: string): void {
    const value = toNumber(text);
    if (value === null) return;
    const discounts = this.state()!.pricing.discounts.map((t, i) =>
      i === index ? { ...t, [field]: field === 'rate' ? Math.round(value * 10) / 1000 : Math.round(value) } : t);
    this.patchPricing({ discounts });
  }

  addTier(): void {
    const discounts = this.state()!.pricing.discounts;
    const next = Math.max(1, ...discounts.map((t) => t.minQty)) + 5;
    this.patchPricing({ discounts: [...discounts, { minQty: next, rate: 0.05 }] });
  }

  removeTier(index: number): void {
    this.patchPricing({ discounts: this.state()!.pricing.discounts.filter((_, i) => i !== index) });
  }

  private patchPricing(change: Partial<AdminPricing>): void {
    this.state.update((s) => (s ? { ...s, pricing: { ...s.pricing, ...change } } : s));
  }

  savePricing(): void {
    this.run(this.admin.savePricing(this.state()!.pricing), 'Tarifs enregistrés. Ils s’appliquent dès maintenant aux devis.',
      (pricing) => this.state.update((s) => (s ? { ...s, pricing } : s)));
  }

  // ── Machine ──
  /** Un champ vidé ou illisible garde sa valeur ; le serveur refuse ce qui sort des bornes. */
  setPrinter(key: keyof AdminPrinter, text: string): void {
    const value = toNumber(text);
    if (value !== null) this.state.update((s) => (s ? { ...s, printer: { ...s.printer, [key]: value } } : s));
  }

  savePrinter(): void {
    this.run(this.admin.savePrinter(this.state()!.printer), 'Réglages de la machine enregistrés. Ils s’appliquent dès maintenant aux devis.',
      (printer) => this.state.update((s) => (s ? { ...s, printer } : s)));
  }

  // ── Vente : livraison, TVA, vendeur ──
  private patchShop(change: Partial<AdminShop>): void {
    this.state.update((s) => (s ? { ...s, shop: { ...s.shop, ...change } } : s));
  }

  setShopPrice(key: 'shippingFlatCents' | 'freeShippingOverCents', text: string): void {
    const cents = eurosToCents(text);
    if (cents !== null) this.patchShop({ [key]: cents });
  }

  setShopText(key: 'sellerName' | 'sellerAddress' | 'sellerSiret' | 'sellerVatNumber', text: string): void {
    this.patchShop({ [key]: key === 'sellerSiret' || key === 'sellerVatNumber' ? text.replace(/\s/g, '').toUpperCase() : text });
  }

  setLead(key: 'leadDays' | 'leadHoursPerDay', text: string): void {
    const value = toNumber(text);
    if (value !== null) this.patchShop({ [key]: Math.round(value) });
  }

  setShopFlag(key: 'pickupEnabled' | 'shippingEnabled', checked: boolean): void {
    this.patchShop({ [key]: checked });
  }

  setVat(mode: string, rateText: string): void {
    const rate = toNumber(rateText);
    this.patchShop({ vatMode: mode === 'rate' ? 'rate' : 'franchise', ...(rate !== null ? { vatRate: rate } : {}) });
  }

  setShippingTier(index: number, column: 0 | 1, text: string): void {
    const value = column === 0 ? toNumber(text) : eurosToCents(text);
    if (value === null) return;
    const tiers = this.state()!.shop.shippingTiers.map((t, i) => (i === index ? (column === 0 ? [Math.round(value), t[1]] : [t[0], value]) : t)) as [number, number][];
    this.patchShop({ shippingTiers: tiers });
  }

  addShippingTier(): void {
    const tiers = this.state()!.shop.shippingTiers;
    this.patchShop({ shippingTiers: [...tiers, [Math.max(0, ...tiers.map((t) => t[0])) + 1000, 990]] });
  }

  removeShippingTier(index: number): void {
    this.patchShop({ shippingTiers: this.state()!.shop.shippingTiers.filter((_, i) => i !== index) });
  }

  saveShop(): void {
    this.run(this.admin.saveShop(this.state()!.shop), 'Règles de vente enregistrées. Elles s’appliquent dès maintenant aux commandes.',
      (shop) => this.patchShop(shop));
  }

  // ── Vitrine : textes de l'atelier, réalisations ──
  setContent(key: keyof AdminContent, text: string): void {
    this.state.update((s) => (s ? { ...s, content: { ...s.content, [key]: text } } : s));
  }

  saveContent(): void {
    this.run(this.admin.saveContent(this.state()!.content), 'Textes enregistrés. Ils apparaissent dès maintenant sur le site.',
      (content) => this.state.update((s) => (s ? { ...s, content } : s)));
  }

  /** Ajoute une réalisation. Le texte alternatif est obligatoire (lecteurs d'écran, référencement). */
  addPhoto(event: Event, file: HTMLInputElement, alt: HTMLInputElement, caption: HTMLInputElement, material: HTMLInputElement): void {
    event.preventDefault();
    const picked = file.files?.[0];
    if (!picked) return this.message.set({ text: 'Choisissez une photo (JPEG, PNG ou WebP, 2 Mo au plus).', error: true });
    if (alt.value.trim().length < 3) return this.message.set({ text: 'Décrivez la photo en quelques mots (texte alternatif).', error: true });
    this.run(this.admin.addPhoto(picked, alt.value.trim(), caption.value.trim(), material.value.trim()), 'Réalisation ajoutée.', () => {
      file.value = ''; alt.value = ''; caption.value = ''; material.value = '';
      this.reload();
    });
  }

  editPhoto(photo: AdminPhoto, key: 'alt' | 'caption' | 'material' | 'position', value: string): void {
    const changed = { ...photo, [key]: key === 'position' ? (toNumber(value) ?? photo.position) : value };
    this.state.update((s) => (s ? { ...s, gallery: s.gallery.map((p) => (p.id === photo.id ? changed : p)) } : s));
  }

  savePhoto(photo: AdminPhoto): void {
    this.run(this.admin.savePhoto(photo), 'Réalisation enregistrée.', () => this.reload());
  }

  removePhoto(photo: AdminPhoto): void {
    this.run(this.admin.removePhoto(photo.id), 'Réalisation retirée du site.', () => this.reload());
  }

  // ── Catalogue ──
  items(def: KindDef): AdminItem[] {
    return this.state()?.[def.kind] ?? [];
  }

  /** Modifie un champ d'une ligne existante ou du brouillon (id vide). */
  edit(def: KindDef, item: AdminItem, key: string, type: string, target: EventTarget | null): void {
    const input = target as HTMLInputElement;
    let value: string | number | boolean = input.value;
    if (type === 'bool') value = input.checked;
    else if (type === 'euro') value = eurosToCents(input.value) ?? (item[key] as number);
    else if (type === 'number') value = toNumber(input.value) ?? (item[key] as number);
    const changed = { ...item, [key]: value };
    if (this.drafts()[def.kind] === item) this.drafts.update((d) => ({ ...d, [def.kind]: changed }));
    else this.state.update((s) => (s ? { ...s, [def.kind]: s[def.kind].map((i) => (i === item ? changed : i)) } : s));
  }

  save(def: KindDef, item: AdminItem): void {
    this.run(this.admin.save(def.kind, item.id, toBody(def, item)), `« ${this.title(item)} » enregistré.`, () => this.reload());
  }

  create(def: KindDef): void {
    const draft = this.drafts()[def.kind];
    const id = slugify(this.title(draft));
    if (!id) return this.message.set({ text: 'Donnez un nom avant d’ajouter.', error: true });
    if (this.items(def).some((i) => i.id === id)) return this.message.set({ text: 'Un élément porte déjà ce nom.', error: true });
    this.run(this.admin.save(def.kind, id, toBody(def, draft)), `« ${this.title(draft)} » ajouté.`, () => {
      this.drafts.update((d) => ({ ...d, [def.kind]: emptyItem(def) }));
      this.reload();
    });
  }

  remove(def: KindDef, item: AdminItem): void {
    this.run(this.admin.remove(def.kind, item.id), `« ${this.title(item)} » supprimé.`, () => this.reload());
  }

  /** Nom affiché d'une ligne : « name » pour la plupart des types, « label » pour les qualités. */
  private title(item: AdminItem): string {
    return String(item['name'] ?? item['label']);
  }

  // ── Commandes ──
  /** État affiché dans l'onglet Commandes ('' : tous). */
  filter = signal('');

  filterBy(status: string): void {
    this.filter.set(status);
    this.open('orders');
  }

  /** Fait avancer une commande ; le numéro de suivi n'est lu que pour une expédition. */
  advance(order: AdminOrder, status: string, tracking: HTMLInputElement | null): void {
    const trackingNumber = status === 'shipped' && tracking ? tracking.value.trim() : '';
    this.run(this.admin.setStatus(order.id, status, trackingNumber),
      `Commande ${order.id.slice(0, 8).toUpperCase()} : « ${this.status(status)} ».`, (updated) => this.replaceOrder(updated));
  }

  saveNote(order: AdminOrder, note: HTMLTextAreaElement): void {
    this.run(this.admin.setNote(order.id, note.value), 'Note enregistrée.', (updated) => this.replaceOrder(updated));
  }

  private replaceOrder(updated: AdminOrder): void {
    this.orders.update((o) => (o ? { ...o, orders: o.orders.map((x) => (x.id === updated.id ? { ...x, ...updated } : x)) } : o));
  }

  /** Lien de la page de suivi du client, à lui renvoyer s'il l'a perdu. */
  trackingLink(order: AdminOrder): string {
    return `${location.origin}/suivi/${order.trackingToken}`;
  }

  /** Où en est le tranchage d'une ligne d'impression. */
  sliceState(code: string): string {
    return ({ pending: 'Tranchage en cours…', failed: 'Tranchage impossible', unavailable: 'Service de tranchage indisponible : estimation conservée' } as Record<string, string>)[code] ?? '';
  }

  /** « 1 h 05 » à partir de secondes. */
  duration(seconds: number): string {
    const minutes = Math.round(seconds / 60);
    return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')}`;
  }

  mailState(code: string): string {
    return ({ sent: 'e-mail envoyé', failed: 'e-mail NON envoyé', disabled: 'e-mail désactivé' } as Record<string, string>)[code] ?? 'e-mail en cours';
  }

  removeOrder(order: AdminOrder): void {
    this.run(this.admin.removeOrder(order.id), `Commande ${order.id.slice(0, 8).toUpperCase()} supprimée, coordonnées et fichiers du client compris.`,
      () => this.open('orders', true));
  }

  // ── Commun ──
  private run<T>(call: Observable<T>, success: string, then: (result: T) => void, always: () => void = () => {}): void {
    if (this.busy()) return;
    this.busy.set(true);
    call.subscribe({
      next: (result) => {
        always();
        this.busy.set(false);
        this.message.set({ text: success, error: false });
        then(result);
        this.api.refresh(true);   // la boutique et le configurateur de cet onglet voient le changement
      },
      error: (e: HttpErrorResponse) => { always(); this.busy.set(false); this.fail(e); },
    });
  }

  private fail(e: HttpErrorResponse): void {
    if (e.status === 401 && this.authenticated()) this.leave();
    this.message.set({ text: e.status === 401 && !this.state() ? 'Identifiant ou mot de passe incorrect.' : errorMessage(e.status, e.error), error: true });
  }

  date(iso: string): string {
    return new Date(iso).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
  }

  /** Libellé d'un état, tel que fourni par le serveur. */
  status(code: string): string {
    return this.orders()?.statuses.find((s) => s.code === code)?.label ?? code;
  }
}
