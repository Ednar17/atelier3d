import { ChangeDetectionStrategy, Component, inject, input, effect, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { euro } from '../core/format';
import { Tracking } from '../core/models';
import { ApiService } from '../services/api.service';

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
        <p>Total : <strong id="tracking-total">{{ euro(o.totalCents) }}</strong></p>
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

  date(iso: string): string {
    return new Date(iso).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' });
  }
}
