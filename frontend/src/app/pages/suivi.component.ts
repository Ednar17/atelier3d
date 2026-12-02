import { ChangeDetectionStrategy, Component, inject, input, effect, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { euro } from '../core/format';
import { Tracking } from '../core/models';
import { ApiService } from '../services/api.service';
import { NAVIGATE } from '../services/cart.service';

/** Page de suivi d'une commande, ouverte par le lien personnel envoyé au client (jamais par le numéro seul). */
@Component({
  selector: 'app-suivi',
  imports: [RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="boutique suivi">
      <p class="eyebrow">Suivi de commande</p>
      @if (order(); as o) {
        <h1>Commande <span class="mono">{{ o.number }}</span></h1>
        <p class="lead">État : <strong id="tracking-status" [attr.data-status]="o.status">{{ o.label }}</strong></p>
        @if (paiement() === 'ok' && o.status === 'pending_payment') {
          <p class="notice" id="payment-pending">Paiement reçu par le prestataire : la confirmation arrive dans un instant. Rechargez la page si l’état ne change pas.</p>
        }
        @if (paiement() === 'annule') {
          <p class="notice warn" id="payment-cancelled">Paiement abandonné : votre commande reste enregistrée, vous pouvez payer plus tard.</p>
        }
        <div class="row wrap suivi-actions">
          @if (o.canPay) {
            <button class="btn primary" id="pay-now" (click)="pay()" [disabled]="paying()">Payer en ligne {{ euro(o.totalCents) }}</button>
          }
          @if (o.invoice) {
            <a class="btn" id="invoice-link" [routerLink]="['/facture', token()]">Voir la facture</a>
          }
        </div>
        @if (!o.canPay && o.payNote) { <p class="notice" id="pay-note">{{ o.payNote }}</p> }
        @if (payError()) { <p class="error" id="pay-error">{{ payError() }}</p> }
        @if (o.trackingNumber) {
          <p>Numéro de suivi du transporteur : <b class="mono" id="tracking-number">{{ o.trackingNumber }}</b></p>
        }
        <ol class="suivi-history" id="tracking-history">
          @for (h of o.history; track $index) {
            <li><b>{{ h.label }}</b> <span class="muted small">{{ date(h.at) }}</span></li>
          }
        </ol>
        <ul class="suivi-lines">
          @for (line of o.lines; track $index) {
            <li>{{ line.qty }} × {{ line.name }} <span class="muted small">{{ line.details }}</span> — {{ euro(line.totalCents) }}</li>
          }
        </ul>
        @if (o.deliveryMode === 'shipping') {
          <p>Envoi : {{ o.shippingCents ? euro(o.shippingCents) : 'offert' }}</p>
        } @else {
          <p>Retrait à l’atelier</p>
        }
        <p>Total : <strong id="tracking-total">{{ euro(o.totalCents) }}</strong>{{ o.vatCents ? ' dont TVA ' + euro(o.vatCents) : '' }}</p>
        <p class="muted small">Cette page est personnelle : ne partagez pas son adresse.</p>
      } @else if (missing()) {
        <h1>Commande introuvable</h1>
        <p class="lead" id="tracking-missing">Ce lien de suivi n’est pas valable. Vérifiez l’adresse reçue par e-mail.</p>
        <a class="btn" routerLink="/">Retour à l’accueil</a>
      } @else {
        <p class="muted">Chargement…</p>
      }
    </main>
  `,
})
export class SuiviComponent {
  private api = inject(ApiService);
  /** Jeton lu dans l'adresse (/suivi/:token). */
  token = input('');
  /** Retour de la page de paiement : ?paiement=ok ou ?paiement=annule. */
  paiement = input('');
  paying = signal(false);
  payError = signal('');
  order = signal<Tracking | null>(null);
  missing = signal(false);
  euro = euro;

  constructor() {
    effect(() => {
      const token = this.token();
      this.api.track(token).subscribe({
        next: (o) => this.order.set(o),
        error: () => this.missing.set(true),
      });
    });
  }

  /** Le numéro de commande est caché ici : on le retrouve par le jeton auprès du serveur. */
  pay(): void {
    this.paying.set(true);
    this.api.trackPay(this.token()).subscribe({
      next: ({ url }) => NAVIGATE.to(url),
      error: () => { this.paying.set(false); this.payError.set('Paiement momentanément indisponible. Réessayez dans un instant.'); },
    });
  }

  date(iso: string): string {
    return new Date(iso).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
  }
}
