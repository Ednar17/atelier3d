import { HttpClient } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { OrderLine } from '../core/models';

export interface DiscountTier { minQty: number; rate: number }
export interface AdminPricing {
  machineHourlyCents: number; setupFeeCents: number; supportRemovalFeeCents: number;
  minUnitCents: number; wasteFactor: number; discounts: DiscountTier[];
}
/** Réglages de la machine (plateau en mm, vitesses, calage de la durée sur les impressions réelles). */
export interface AdminPrinter {
  bedX: number; bedY: number; bedZ: number; lineWidth: number; walls: number; avgSpeed: number;
  layerOverhead: number; warmup: number; supportDensity: number; timeFactor: number; priceTolerance: number;
}
/** Une ligne de catalogue vue par l'administrateur (les champs dépendent du type). */
export type AdminItem = { id: string; position: number } & Record<string, string | number | boolean>;
export type AdminKind = 'materials' | 'qualities' | 'colors' | 'products';

/** Règles de vente : livraison, TVA, vendeur. invoiceNext et paiement : lecture seule. */
export interface AdminShop {
  pickupEnabled: boolean; shippingEnabled: boolean; shippingFlatCents: number; shippingTiers: [number, number][];
  freeShippingOverCents: number; vatMode: 'franchise' | 'rate'; vatRate: number; sellerName: string; sellerAddress: string;
  sellerSiret: string; sellerVatNumber: string; leadDays: number; leadHoursPerDay: number; invoiceNext: number;
  paymentEnabled: boolean; paymentProvider: string;
}
/** Textes de l'atelier (présentation, coordonnées, pages légales). */
export interface AdminContent {
  about: string; contactEmail: string; contactPhone: string; contactAddress: string; legalMentions: string; cgv: string; privacy: string;
}
export interface AdminPhoto { id: number; url: string; alt: string; caption: string; material: string; position: number }
/** Point de la liste de contrôle avant ouverture, calculé par le serveur à partir de l'état réel. */
export interface Check { id: string; label: string; ok: boolean; detail: string }
export interface AdminState {
  pricing: AdminPricing;
  printer: AdminPrinter;
  shop: AdminShop;
  content: AdminContent;
  gallery: AdminPhoto[];
  materials: AdminItem[]; qualities: AdminItem[]; colors: AdminItem[]; products: AdminItem[];
  icons: string[];
}
/** Ligne de commande vue par l'administrateur : hasFile faux pour une impression = fichier à demander au client. */
export interface AdminOrderLine extends OrderLine {
  id: number; fileName: string; fileSize: number; hasFile: boolean;
  /** Tranchage : '' (aucun), pending, done, failed, unavailable. */
  sliceStatus: string; sliceMessage: string; firmUnitCents: number | null; firmTotalCents: number | null;
  sliceSeconds: number | null; sliceGrams: number | null; engineVersion: string; hasGcode: boolean;
}
/** emailStatus : sent, failed, disabled (SMTP non configuré) ou vide (envoi en cours). */
export interface AdminEvent { status: string; at: string; emailStatus: string }
export interface AdminOrder {
  id: string; status: string; totalCents: number; currency: string; needsReview: boolean;
  customerEmail: string; customerName: string; createdAt: string; lines: AdminOrderLine[];
  note: string; trackingNumber: string; trackingToken: string; events: AdminEvent[]; next: string[];
  deliveryMode: string; shippingCents: number; shipName: string; shipAddress: string; shipPostcode: string;
  shipCity: string; shipCountry: string; vatCents: number; invoiceNumber: number | null; paymentRef: string;
  priceToConfirm: boolean;
}
export interface AdminOrders {
  total: number; orders: AdminOrder[]; mailEnabled: boolean; slicerEnabled: boolean; statuses: { code: string; label: string }[];
}
/** Compte connecté. provisional : identifiants de départ encore en place, à remplacer. */
export interface AdminAccount { authenticated: boolean; username: string; provisional: boolean }
export interface AccountChange { currentPassword: string; username: string; newPassword?: string }

/** Appels de l'administration. La session tient dans un cookie HttpOnly : le code n'y a jamais accès. */
@Injectable({ providedIn: 'root' })
export class AdminService {
  private http = inject(HttpClient);

  session(): Observable<AdminAccount> { return this.http.get<AdminAccount>('api/admin/session'); }
  login(username: string, password: string): Observable<void> { return this.http.post<void>('api/admin/login', { username, password }); }
  saveAccount(change: AccountChange): Observable<AdminAccount> { return this.http.put<AdminAccount>('api/admin/account', change); }
  logout(): Observable<void> { return this.http.post<void>('api/admin/logout', {}); }
  state(): Observable<AdminState> { return this.http.get<AdminState>('api/admin/state'); }
  orders(status = ''): Observable<AdminOrders> {
    return this.http.get<AdminOrders>('api/admin/orders', status ? { params: { status } } : {});
  }
  setStatus(id: string, status: string, trackingNumber: string): Observable<AdminOrder> {
    return this.http.put<AdminOrder>(`api/admin/orders/${encodeURIComponent(id)}/status`, { status, trackingNumber });
  }
  setNote(id: string, note: string): Observable<AdminOrder> {
    return this.http.put<AdminOrder>(`api/admin/orders/${encodeURIComponent(id)}/note`, { note });
  }
  savePricing(pricing: AdminPricing): Observable<AdminPricing> { return this.http.put<AdminPricing>('api/admin/pricing', pricing); }
  /** Envoie les règles de vente (sans le compteur de factures ni l'état du paiement, non modifiables). */
  saveShop(shop: AdminShop): Observable<AdminShop> {
    const { invoiceNext: _next, paymentEnabled: _enabled, paymentProvider: _provider, shippingTiers, ...rules } = shop;
    return this.http.put<AdminShop>('api/admin/shop', {
      ...rules, shippingTiers: shippingTiers.map(([maxGrams, priceCents]) => ({ maxGrams, priceCents })),
    });
  }
  checklist(): Observable<Check[]> { return this.http.get<Check[]>('api/admin/checklist'); }
  saveContent(content: AdminContent): Observable<AdminContent> { return this.http.put<AdminContent>('api/admin/content', content); }
  /** Photo envoyée brute : le serveur contrôle son type réel et son poids. */
  addPhoto(file: File, alt: string, caption: string, material: string): Observable<AdminPhoto> {
    return this.http.post<AdminPhoto>('api/admin/gallery', file, { params: { alt, caption, material }, headers: { 'Content-Type': file.type } });
  }
  savePhoto(photo: AdminPhoto): Observable<AdminPhoto> {
    return this.http.put<AdminPhoto>(`api/admin/gallery/${photo.id}`, { alt: photo.alt, caption: photo.caption, material: photo.material, position: photo.position });
  }
  removePhoto(id: number): Observable<void> { return this.http.delete<void>(`api/admin/gallery/${id}`); }
  savePrinter(printer: AdminPrinter): Observable<AdminPrinter> { return this.http.put<AdminPrinter>('api/admin/printer', printer); }

  save(kind: AdminKind, id: string, body: Record<string, unknown>): Observable<AdminItem> {
    return this.http.put<AdminItem>(`api/admin/${kind}/${encodeURIComponent(id)}`, body);
  }

  /** Efface une commande et les coordonnées de son client (droit à l'effacement). */
  removeOrder(id: string): Observable<void> {
    return this.http.delete<void>(`api/admin/orders/${encodeURIComponent(id)}`);
  }

  remove(kind: AdminKind, id: string): Observable<void> {
    return this.http.delete<void>(`api/admin/${kind}/${encodeURIComponent(id)}`);
  }
}
