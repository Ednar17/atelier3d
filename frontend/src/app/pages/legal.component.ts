import { ChangeDetectionStrategy, Component, effect, inject, input, signal } from '@angular/core';
import { Page } from '../core/models';
import { ApiService } from '../services/api.service';

/**
 * Page légale (mentions, CGV, confidentialité). Contenu rédigé par le gérant ; tant qu'il ne l'a pas
 * fait, la page montre le gabarit des rubriques, clairement marqué « à compléter » : aucun texte
 * juridique n'est inventé ni présenté comme valable.
 */
@Component({
  selector: 'app-legal',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="boutique legal">
      @if (page(); as p) {
        <h1>{{ p.title }}</h1>
        @if (p.complete) {
          <div class="legal-text pre" id="legal-content">{{ p.content }}</div>
        } @else {
          <p class="notice warn" id="legal-todo">Page à compléter par l’atelier : son contenu n’a pas encore été rédigé. Les rubriques ci-dessous indiquent ce qu’elle doit contenir ; elles ne constituent pas un texte valable.</p>
          <ul class="legal-sections">
            @for (s of p.sections; track s) { <li>{{ s }} — <em>à compléter</em></li> }
          </ul>
        }
      } @else if (failed()) {
        <p class="notice" id="legal-error">Page momentanément indisponible.</p>
      } @else {
        <p class="muted">Chargement…</p>
      }
    </main>
  `,
})
export class LegalComponent {
  private api = inject(ApiService);
  /** Fourni par la route (data). */
  slug = input('');
  page = signal<Page | null>(null);
  failed = signal(false);

  constructor() {
    effect(() => {
      this.api.page(this.slug()).subscribe({ next: (p) => this.page.set(p), error: () => this.failed.set(true) });
    });
  }
}
