import { HttpErrorResponse } from '@angular/common/http';
import { NgTemplateOutlet } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { Observable } from 'rxjs';
import { KINDS, KindDef, centsToEuros, emptyItem, errorMessage, eurosToCents, slugify, toBody, toNumber } from '../core/admin-fields';
import { euro } from '../core/format';
import { AdminItem, AdminOrder, AdminOrders, AdminPricing, AdminService, AdminState } from '../services/admin.service';
import { ApiService } from '../services/api.service';

type Tab = 'pricing' | 'orders' | KindDef['kind'];
const PRICING_FIELDS: { key: keyof AdminPricing; id: string; label: string; hint: string }[] = [
  { key: 'machineHourlyCents', id: 'p-machine', label: 'Heure machine (€)', hint: 'Facturée au temps d’impression estimé.' },
  { key: 'setupFeeCents', id: 'p-setup', label: 'Préparation (€)', hint: 'Une fois par référence commandée.' },
  { key: 'supportRemovalFeeCents', id: 'p-support', label: 'Retrait des supports (€)', hint: 'Par pièce imprimée avec supports.' },
  { key: 'minUnitCents', id: 'p-min', label: 'Prix minimum par pièce (€)', hint: 'Plancher appliqué avant remise.' },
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

  /** null : vérification en cours ; false : formulaire de connexion ; true : connecté. */
  authenticated = signal<boolean | null>(null);
  unavailable = signal(false);
  busy = signal(false);
  message = signal<{ text: string; error: boolean } | null>(null);
  tab = signal<Tab>('pricing');
  state = signal<AdminState | null>(null);
  orders = signal<AdminOrders | null>(null);
  /** Lignes en cours de création, une par type de catalogue. */
  drafts = signal<Record<string, AdminItem>>(Object.fromEntries(KINDS.map((k) => [k.kind, emptyItem(k)])));
  current = computed(() => KINDS.find((k) => k.kind === this.tab()) ?? null);

  constructor() {
    this.admin.session().subscribe({
      next: () => this.enter(),
      error: (e: HttpErrorResponse) => {
        this.unavailable.set(e.status === 404);
        this.authenticated.set(false);
      },
    });
  }

  // ── Session ──
  login(event: Event, password: HTMLInputElement): void {
    event.preventDefault();
    if (this.busy() || !password.value) return;
    this.busy.set(true);
    this.admin.login(password.value).subscribe({
      next: () => { password.value = ''; this.busy.set(false); this.message.set(null); this.enter(); },
      error: (e: HttpErrorResponse) => { password.value = ''; this.busy.set(false); this.fail(e); },
    });
  }

  logout(): void {
    this.admin.logout().subscribe({ next: () => this.leave(), error: () => this.leave() });
  }

  private enter(): void {
    this.authenticated.set(true);
    this.reload();
  }

  private leave(): void {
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
    if (tab === 'orders') this.admin.orders().subscribe({ next: (o) => this.orders.set(o), error: (e) => this.fail(e) });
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
  removeOrder(order: AdminOrder): void {
    this.run(this.admin.removeOrder(order.id), `Commande ${order.id.slice(0, 8).toUpperCase()} supprimée, coordonnées du client comprises.`,
      () => this.open('orders', true));
  }

  // ── Commun ──
  private run<T>(call: Observable<T>, success: string, then: (result: T) => void): void {
    if (this.busy()) return;
    this.busy.set(true);
    call.subscribe({
      next: (result) => {
        this.busy.set(false);
        this.message.set({ text: success, error: false });
        then(result);
        this.api.refresh(true);   // la boutique et le configurateur de cet onglet voient le changement
      },
      error: (e: HttpErrorResponse) => { this.busy.set(false); this.fail(e); },
    });
  }

  private fail(e: HttpErrorResponse): void {
    if (e.status === 401 && this.authenticated()) this.leave();
    this.message.set({ text: e.status === 401 && !this.state() ? 'Mot de passe incorrect.' : errorMessage(e.status, e.error), error: true });
  }

  date(iso: string): string {
    return new Date(iso).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
  }

  status(code: string): string {
    return code === 'pending_payment' ? 'En attente de paiement' : code;
  }
}
