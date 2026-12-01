import { DOCUMENT } from '@angular/common';
import { Injectable, effect, inject } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { Meta } from '@angular/platform-browser';
import { ActivatedRouteSnapshot, NavigationEnd, Router } from '@angular/router';
import { filter, map } from 'rxjs';
import { AppConfig } from '../core/models';
import { ApiService } from './api.service';

/**
 * Données structurées schema.org de la page, alimentées par les réglages du gérant (rien d'inventé :
 * sans raison sociale, pas de LocalBusiness). Fonction pure.
 */
export function structuredData(path: string, origin: string, config: AppConfig | null): object | null {
  if (!config) return null;
  if (path === '/' && config.site.sellerName) {
    const s = config.site;
    return {
      '@context': 'https://schema.org', '@type': 'LocalBusiness', name: s.sellerName, url: origin + '/',
      ...(s.contactEmail ? { email: s.contactEmail } : {}),
      ...(s.contactPhone ? { telephone: s.contactPhone } : {}),
      ...(s.contactAddress ? { address: s.contactAddress } : {}),
    };
  }
  if (path === '/boutique' && config.products.length) {
    return {
      '@context': 'https://schema.org', '@type': 'ItemList',
      itemListElement: config.products.map((p, i) => ({
        '@type': 'ListItem', position: i + 1,
        item: { '@type': 'Product', name: p.name, description: p.description, category: p.category,
          offers: { '@type': 'Offer', price: (p.priceCents / 100).toFixed(2), priceCurrency: 'EUR', availability: 'https://schema.org/InStock' } },
      })),
    };
  }
  return null;
}

/** Description, Open Graph, exclusion de l'indexation et données structurées, page par page. */
@Injectable({ providedIn: 'root' })
export class SeoService {
  private meta = inject(Meta);
  private doc = inject(DOCUMENT);
  private router = inject(Router);
  private api = inject(ApiService);
  private url = toSignal(this.router.events.pipe(filter((e) => e instanceof NavigationEnd), map(() => this.router.url)),
    { initialValue: this.router.url });

  constructor() {
    effect(() => this.apply(this.url(), this.api.config()));
  }

  private apply(url: string, config: AppConfig | null): void {
    let route: ActivatedRouteSnapshot = this.router.routerState.snapshot.root;
    while (route.firstChild) route = route.firstChild;
    const data = route.data as { description?: string; noindex?: boolean };
    const path = url.split(/[?#]/)[0];
    const origin = this.doc.location.origin;
    if (data.description) this.meta.updateTag({ name: 'description', content: data.description });
    this.meta.updateTag({ property: 'og:title', content: this.doc.title });
    this.meta.updateTag({ property: 'og:description', content: data.description ?? '' });
    this.meta.updateTag({ property: 'og:url', content: origin + path });
    // Suivi, facture, administration : pages personnelles ou privées, jamais indexées.
    if (data.noindex) this.meta.updateTag({ name: 'robots', content: 'noindex, nofollow' });
    else this.meta.removeTag('name="robots"');
    // Bloc de données (type application/ld+json) : jamais exécuté, donc hors du champ « aucun script en ligne ».
    this.doc.getElementById('donnees-structurees')?.remove();
    const json = structuredData(path, origin, config);
    if (json) {
      const block = this.doc.createElement('script');
      block.type = 'application/ld+json';
      block.id = 'donnees-structurees';
      block.textContent = JSON.stringify(json);
      this.doc.head.appendChild(block);
    }
  }
}
