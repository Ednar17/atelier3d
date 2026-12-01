import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { CartDrawerComponent } from './components/cart-drawer.component';
import { CartService } from './services/cart.service';
import { SeoService } from './services/seo.service';

// Aucun composant ne déclare de styles : tout est dans src/styles.css. Angular n'injecte
// ainsi aucune balise <style>, ce qui permet une politique CSP sans 'unsafe-inline'.
@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, CartDrawerComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <header class="site-header">
      <a class="brand" routerLink="/">Atelier<span>3D</span></a>
      <nav>
        <a routerLink="/" routerLinkActive="active" [routerLinkActiveOptions]="{ exact: true }">Devis<span class="wide"> sur mesure</span></a>
        <a routerLink="/boutique" routerLinkActive="active">Boutique</a>
      </nav>
      <button id="cart-btn" class="btn ghost" (click)="cart.open.set(true)">
        Panier
        @if (cart.count(); as n) {
          <span id="cart-count" class="badge">{{ n }}</span>
        }
      </button>
    </header>

    <router-outlet />

    <footer class="site-footer">
      <span class="brand">Atelier<span>3D</span></span>
      <nav class="muted small footer-links" aria-label="Informations">
        <a class="muted" routerLink="/" fragment="a-propos">Qui sommes-nous</a>
        <a class="muted" routerLink="/mentions-legales">Mentions légales</a>
        <a class="muted" routerLink="/cgv">CGV</a>
        <a class="muted" routerLink="/confidentialite">Confidentialité</a>
        <a class="muted" routerLink="/admin">Administration</a>
      </nav>
    </footer>

    <app-cart-drawer />
  `,
})
export class AppComponent {
  cart = inject(CartService);
  private seo = inject(SeoService);       // description, Open Graph, noindex, données structurées
}
