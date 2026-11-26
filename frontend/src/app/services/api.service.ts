import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable } from 'rxjs';
import { AppConfig, OrderCreated, OrderItem, OrderQuote, PrintEstimate, PrintQuoteRequest } from '../core/models';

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

  /** Recharge le catalogue (au démarrage, puis après une modification dans l'administration). */
  refresh(force = false): void {
    // force : ignore la copie gardée une minute par le navigateur (après une modification).
    const options = force ? { headers: { 'Cache-Control': 'no-cache' } } : {};
    this.http.get<AppConfig>('api/config', options).subscribe({
      next: (c) => { this.config.set(c); this.configError.set(false); },
      error: () => this.configError.set(true),
    });
  }

  quotePrint(body: PrintQuoteRequest): Observable<PrintEstimate> {
    return this.http.post<PrintEstimate>('api/quotes/print', body);
  }

  quoteOrder(items: OrderItem[]): Observable<OrderQuote> {
    return this.http.post<OrderQuote>('api/orders/quote', { items });
  }

  createOrder(items: OrderItem[]): Observable<OrderCreated> {
    return this.http.post<OrderCreated>('api/orders', { items });
  }
}
