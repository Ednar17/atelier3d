import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { euro } from '../core/format';
import { Color, Product } from '../core/models';
import { ApiService } from '../services/api.service';
import { CartService } from '../services/cart.service';

// Couleur présentée par défaut : on alterne pour que la vitrine soit vivante.
const SHOWCASE = ['orange', 'blanc', 'bleu', 'vert', 'gris', 'rouge'];

@Component({
  selector: 'app-boutique',
  imports: [RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <main class="boutique">
      <div class="boutique-head">
        <div>
          <p class="eyebrow">Prêts à imprimer</p>
          <h1>La boutique</h1>
          <p class="lead">Des objets déjà au catalogue, imprimés à la commande dans la couleur de votre choix.</p>
        </div>
        <div class="chips" id="filters">
          @for (c of categories(); track c) {
            <button class="chip" [class.active]="c === category()" (click)="category.set(c)">{{ c }}</button>
          }
        </div>
      </div>

      @if (api.configError()) {
        <p class="error">Le catalogue est momentanément indisponible. Réessayez dans un instant.</p>
      }

      <div class="products" id="products">
        @for (p of visible(); track p.id) {
          <article class="product" [attr.data-id]="p.id">
            <div class="thumb">
              <svg viewBox="0 0 100 100" [attr.fill]="colorOf(p).hex" aria-hidden="true">
                @switch (p.icon) {
                  @case ('phone') { <path d="M30 78h40l-6-14H36z" /><rect x="38" y="18" width="24" height="46" rx="4" transform="rotate(12 50 41)" /> }
                  @case ('pot') { <path d="M26 36h48l-8 44H34z" /><path d="M50 36c-2-12 4-20 14-22-1 10-5 18-14 22zM50 36c0-9-6-14-14-15 1 8 6 13 14 15z" opacity=".55" /> }
                  @case ('cable') { <circle cx="32" cy="38" r="12" /><circle cx="68" cy="38" r="12" /><circle cx="50" cy="66" r="12" /> }
                  @case ('hook') { <path d="M44 16h12v40a14 14 0 0 1-28 0h10a4 4 0 0 0 8 0z" /><rect x="38" y="12" width="24" height="10" rx="2" /> }
                  @case ('box') { <rect x="18" y="30" width="64" height="44" rx="4" /><path d="M18 46h64M40 30v44M62 30v44" stroke="#0c0f14" stroke-width="3" opacity=".6" /> }
                  @case ('bits') { <rect x="16" y="54" width="68" height="20" rx="4" /><path d="M26 54V34h6v20zM40 54V28h6v26zM54 54V34h6v20zM68 54V28h6v26z" opacity=".6" /> }
                  @case ('lamp') { <path d="M34 22h32l12 44H22z" /><rect x="46" y="66" width="8" height="14" opacity=".6" /> }
                  @case ('key') { <circle cx="34" cy="50" r="16" /><rect x="48" y="45" width="36" height="10" rx="2" /><rect x="70" y="55" width="7" height="10" opacity=".6" /> }
                }
              </svg>
            </div>
            <div class="product-body">
              <span class="tag">{{ p.category }}</span>
              <h3>{{ p.name }}</h3>
              <p class="muted small">{{ p.description }}</p>
              <label class="field small">Couleur
                <select class="color" [value]="colorOf(p).id" (change)="pickColor(p, $any($event.target).value)">
                  @for (c of colors(); track c.id) {
                    <option [value]="c.id" [selected]="c.id === colorOf(p).id">{{ c.name }}</option>
                  }
                </select>
              </label>
              <div class="row">
                <strong class="price">{{ euro(p.priceCents) }}</strong>
                <button class="btn primary small add" (click)="add(p)">Ajouter</button>
              </div>
            </div>
          </article>
        }
      </div>

      <p class="custom-cta">Vous ne trouvez pas votre bonheur ? <a routerLink="/" fragment="devis">Faites imprimer votre propre fichier →</a></p>
    </main>
  `,
})
export class BoutiqueComponent {
  api = inject(ApiService);
  private cart = inject(CartService);
  euro = euro;

  category = signal('Tout');
  private chosen = signal<Record<string, string>>({});

  products = computed(() => this.api.config()?.products ?? []);
  colors = computed(() => this.api.config()?.colors ?? []);
  categories = computed(() => ['Tout', ...new Set(this.products().map((p) => p.category))]);
  visible = computed(() => this.products().filter((p) => this.category() === 'Tout' || p.category === this.category()));

  colorOf(p: Product): Color {
    const colors = this.colors();
    const id = this.chosen()[p.id] ?? SHOWCASE[this.products().indexOf(p) % SHOWCASE.length];
    return colors.find((c) => c.id === id) ?? colors[0];
  }

  pickColor(p: Product, colorId: string): void {
    this.chosen.update((c) => ({ ...c, [p.id]: colorId }));
  }

  add(p: Product): void {
    const color = this.colorOf(p);
    this.cart.add({
      key: `product:${p.id}:${color.id}`,
      name: p.name,
      details: color.name,
      order: { type: 'product', id: p.id, color: color.id, qty: 1 },
    });
  }
}
