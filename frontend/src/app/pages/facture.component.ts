import { ChangeDetectionStrategy, Component, effect, inject, input, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { euro } from '../core/format';
import { Invoice } from '../core/models';
import { ApiService } from '../services/api.service';

/** Impression : remplaçable dans les tests. */
export const PRINTER = { print: (): void => window.print() };

/** Facture imprimable (HTML et feuille de style d'impression, aucune bibliothèque PDF). */
@Component({
  selector: 'app-facture',
  imports: [RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="facture">
      @if (invoice(); as f) {
        <div class="facture-actions no-print">
          <button class="btn primary" id="print-invoice" (click)="print()">Imprimer ou enregistrer en PDF</button>
          <a class="btn ghost" [routerLink]="['/suivi', token()]">Retour au suivi</a>
        </div>
        <header class="facture-head">
          <div class="facture-seller">
            @if (f.seller.name) {
              <strong>{{ f.seller.name }}</strong>
              <div class="pre">{{ f.seller.address }}</div>
              @if (f.seller.siret) { <div>SIRET {{ f.seller.siret }}</div> }
              @if (f.seller.vatNumber) { <div>TVA intracommunautaire {{ f.seller.vatNumber }}</div> }
            } @else {
              <strong class="bad" id="seller-missing">Coordonnées du vendeur à compléter dans l’administration (onglet Vente).</strong>
            }
          </div>
          <div class="facture-meta">
            <h1>Facture <span id="invoice-number">{{ f.number }}</span></h1>
            <div>Date : {{ date(f.date) }}</div>
            <div>Commande {{ f.order }}</div>
          </div>
        </header>
        <section class="facture-customer">
          <b>Client</b>
          <div>{{ f.customer.name }}</div>
          <div class="pre">{{ f.customer.address }}</div>
        </section>
        <table class="facture-lines">
          <thead><tr><th>Désignation</th><th>Qté</th><th>Prix unitaire TTC</th><th>Total TTC</th></tr></thead>
          <tbody>
            @for (line of f.lines; track $index) {
              <tr>
                <td>{{ line.name }}<div class="small muted">{{ line.details }}</div></td>
                <td>{{ line.qty }}</td>
                <td>{{ euro(line.unitCents) }}{{ line.feeCents ? ' + ' + euro(line.feeCents) + ' de préparation' : '' }}</td>
                <td>{{ euro(line.totalCents) }}</td>
              </tr>
            }
            @if (f.deliveryMode === 'shipping') {
              <tr><td>Envoi</td><td>1</td><td>{{ euro(f.shippingCents) }}</td><td>{{ euro(f.shippingCents) }}</td></tr>
            }
          </tbody>
        </table>
        <table class="facture-totals" id="invoice-totals">
          @if (f.vat.mode === 'rate') {
            <tr><th>Total HT</th><td>{{ euro(f.vat.htCents) }}</td></tr>
            <tr><th>TVA {{ f.vat.rate }} %</th><td>{{ euro(f.vat.vatCents) }}</td></tr>
          }
          <tr><th>Total TTC</th><td><strong>{{ euro(f.totalCents) }}</strong></td></tr>
        </table>
        @if (f.vat.mention) { <p class="facture-mention" id="vat-mention">{{ f.vat.mention }}</p> }
        <p class="small muted">Facture acquittée.</p>
      } @else if (missing()) {
        <p class="notice" id="invoice-missing">{{ missing() }}</p>
      } @else {
        <p class="muted">Chargement…</p>
      }
    </main>
  `,
})
export class FactureComponent {
  private api = inject(ApiService);
  token = input('');
  invoice = signal<Invoice | null>(null);
  missing = signal('');
  euro = euro;

  constructor() {
    effect(() => {
      this.api.invoice(this.token()).subscribe({
        next: (f) => this.invoice.set(f),
        error: () => this.missing.set('Pas de facture pour ce lien : elle est émise quand la commande est payée.'),
      });
    });
  }

  print(): void {
    PRINTER.print();
  }

  date(iso: string): string {
    return new Date(iso).toLocaleDateString('fr-FR');
  }
}
