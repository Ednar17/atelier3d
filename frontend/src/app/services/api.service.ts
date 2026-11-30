import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable } from 'rxjs';
import { AppConfig, Contact, OrderCreated, OrderItem, OrderQuote, PrintEstimate, PrintQuoteRequest, Tracking } from '../core/models';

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

  quoteOrder(items: OrderItem[]): Observable<OrderQuote> {
    return this.http.post<OrderQuote>('api/orders/quote', { items });
  }

  createOrder(items: OrderItem[], contact: Contact): Observable<OrderCreated> {
    return this.http.post<OrderCreated>('api/orders', { items, contact });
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
