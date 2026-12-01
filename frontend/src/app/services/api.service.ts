import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable } from 'rxjs';
import { AppConfig, Contact, Delivery, DeliveryMode, Invoice, OrderCreated, OrderItem, OrderQuote, PrintEstimate, Page, PrintQuoteRequest, Tracking } from '../core/models';

const CATALOGUE_ENTRY = 'atelier3d.catalogue.v';

/** Seul point de contact avec le serveur : les composants ne connaissent pas les URL. */
@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);

  /** Catalogue chargé une seule fois et partagé par toutes les pages. */
  readonly config = signal<AppConfig | null>(null);
  readonly configError = signal(false);

  constructor() {
    this.refresh();
  }

  /**
   * Recharge le catalogue (au démarrage, puis après une modification dans l'administration).
   *
   * force : le catalogue vient d'être modifié depuis ce navigateur. On change alors l'adresse
   * demandée (paramètre « v »), ce qui contourne la copie d'une minute gardée par le navigateur.
   * Demander « sans cache » par un en-tête ne suffit pas : Safari n'en tient pas compte.
   * La version est mémorisée pour que les pages suivantes de ce navigateur restent à jour.
   */
  refresh(force = false): void {
    if (force) this.remember(String(Date.now()));
    const version = this.recall();
    this.http.get<AppConfig>(version ? `api/config?v=${version}` : 'api/config').subscribe({
      next: (c) => { this.config.set(c); this.configError.set(false); },
      error: () => this.configError.set(true),
    });
  }

  private recall(): string {
    try {
      return /^\d{1,16}$/.exec(localStorage.getItem(CATALOGUE_ENTRY) ?? '')?.[0] ?? '';
    } catch {
      return '';   // stockage indisponible : on se contente du cache normal
    }
  }

  private remember(version: string): void {
    try {
      localStorage.setItem(CATALOGUE_ENTRY, version);
    } catch { /* stockage indisponible */ }
  }

  quotePrint(body: PrintQuoteRequest): Observable<PrintEstimate> {
    return this.http.post<PrintEstimate>('api/quotes/print', body);
  }

  quoteOrder(items: OrderItem[], mode: DeliveryMode): Observable<OrderQuote> {
    return this.http.post<OrderQuote>('api/orders/quote', { items, delivery: { mode } });
  }

  createOrder(items: OrderItem[], contact: Contact, delivery: Delivery): Observable<OrderCreated> {
    return this.http.post<OrderCreated>('api/orders', { items, contact, delivery });
  }

  /** Page de paiement hébergée par le prestataire, au montant fixé par le serveur. */
  pay(orderId: string, token: string): Observable<{ url: string }> {
    return this.http.post<{ url: string }>(`api/orders/${encodeURIComponent(orderId)}/pay`, { token });
  }

  /** Paiement depuis la page de suivi (seul le jeton est connu). */
  trackPay(token: string): Observable<{ url: string }> {
    return this.http.post<{ url: string }>(`api/track/${encodeURIComponent(token)}/pay`, {});
  }

  page(slug: string): Observable<Page> {
    return this.http.get<Page>(`api/pages/${encodeURIComponent(slug)}`);
  }

  invoice(token: string): Observable<Invoice> {
    return this.http.get<Invoice>(`api/invoice/${encodeURIComponent(token)}`);
  }

  /** État d'une commande, par le jeton de sa page de suivi. */
  track(token: string): Observable<Tracking> {
    return this.http.get<Tracking>(`api/track/${encodeURIComponent(token)}`);
  }

  /** Envoie le fichier d'origine de la ligne « impression » n° index d'une commande qui vient d'être créée. */
  uploadFile(orderId: string, index: number, token: string, file: File): Observable<void> {
    return this.http.put<void>(`api/orders/${encodeURIComponent(orderId)}/files/${index}`, file, {
      params: { name: file.name },
      headers: { 'Content-Type': 'application/octet-stream', 'X-Upload-Token': token },
    });
  }
}
