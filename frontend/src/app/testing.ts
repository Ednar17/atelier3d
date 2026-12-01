// Outils partagés par les tests unitaires (jamais inclus dans le site).
import { provideHttpClient, withXhr } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { Provider, EnvironmentProviders } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { AppConfig, PrintEstimate } from './core/models';
import { AdminState } from './services/admin.service';

export const CONFIG: AppConfig = {
  site: { about: '', contactEmail: '', contactPhone: '', contactAddress: '', sellerName: '', pages: { 'mentions-legales': false, cgv: false, confidentialite: false } },
  gallery: [],
  sale: { leadDays: 3, pickup: true, shipping: true, freeShippingOverCents: 0, vatMode: 'franchise', vatRate: 20, paymentEnabled: false },
  bed: [256, 256, 256],
  minUnitCents: 500,
  technologies: [
    { id: 'fdm', label: 'Impression FDM', enabled: true, note: 'Fil fondu' },
    { id: 'resin', label: 'Impression résine', enabled: false, note: 'Bientôt' },
  ],
  materials: [
    { id: 'pla', name: 'PLA', density: 1.24, note: 'Standard', uses: 'Prototypes', strength: 'Rigide', heat: 'Jusqu’à 55 °C', look: 'Mat' },
    { id: 'petg', name: 'PETG', density: 1.27, note: 'Résistant', uses: '', strength: '', heat: '', look: '' },
  ],
  qualities: [
    { id: 'standard', label: 'Standard — 0,20 mm', layer: 0.2 },
    { id: 'fine', label: 'Fin — 0,12 mm', layer: 0.12 },
  ],
  colors: [
    { id: 'orange', name: 'Orange', hex: '#f26b21' },
    { id: 'blanc', name: 'Blanc', hex: '#eceff1' },
    { id: 'noir', name: 'Noir', hex: '#2b2e33' },
  ],
  products: [
    { id: 'crochet', name: 'Crochet mural', category: 'Maison', priceCents: 490, icon: 'hook', description: 'Solide' },
    { id: 'boite', name: 'Boîte', category: 'Atelier', priceCents: 1200, icon: 'box', description: '8 cases' },
    { id: 'lampe', name: 'Abat-jour', category: 'Déco', priceCents: 2400, icon: 'lamp', description: 'Spirale' },
  ],
};

export const ESTIMATE: PrintEstimate = {
  grams: 25.8, supportGrams: 2.1, seconds: 5460, layers: 250, materialCents: 65, machineCents: 379,
  supportCents: 150, setupCents: 300, discount: 0, unitCents: 595, totalCents: 895, leadDays: 4,
};

export const ADMIN_STATE: AdminState = {
  pricing: {
    machineHourlyCents: 250, setupFeeCents: 300, supportRemovalFeeCents: 150, minUnitCents: 500, wasteFactor: 1.08,
    discounts: [{ minQty: 5, rate: 0.05 }, { minQty: 10, rate: 0.1 }],
  },
  shop: {
    pickupEnabled: true, shippingEnabled: true, shippingFlatCents: 1490, shippingTiers: [[1000, 690], [3000, 990]],
    freeShippingOverCents: 0, vatMode: 'franchise', vatRate: 20, sellerName: '', sellerAddress: '', sellerSiret: '',
    sellerVatNumber: '', leadDays: 3, leadHoursPerDay: 8, invoiceNext: 1, paymentEnabled: false, paymentProvider: '',
  },
  content: { about: '', contactEmail: '', contactPhone: '', contactAddress: '', legalMentions: '', cgv: '', privacy: '' },
  gallery: [],
  printer: {
    bedX: 256, bedY: 256, bedZ: 256, lineWidth: 0.42, walls: 3, avgSpeed: 55,
    layerOverhead: 4, warmup: 300, supportDensity: 0.15, timeFactor: 1, priceTolerance: 15,
  },
  materials: [{ id: 'pla', position: 0, name: 'PLA', density: 1.24, pricePerKgCents: 2500, speedFactor: 1, note: 'Standard' }],
  qualities: [{ id: 'standard', position: 0, label: 'Standard — 0,20 mm', layer: 0.2 }],
  colors: [{ id: 'noir', position: 0, name: 'Noir', hex: '#2b2e33' }],
  products: [{ id: 'crochet', position: 0, name: 'Crochet mural', category: 'Maison', priceCents: 490, icon: 'hook', description: 'Solide', active: true, weightGrams: 100 }],
  icons: ['phone', 'hook', 'box'],
};

/** Fournisseurs HTTP de test : aucune requête ne part réellement. */
export const httpTesting = (): (Provider | EnvironmentProviders)[] => [provideHttpClient(withXhr()), provideHttpClientTesting()];

/** Répond à toutes les demandes de catalogue en attente. */
export function flushConfig(http: HttpTestingController, config: AppConfig = CONFIG): void {
  http.match((r) => r.url.startsWith('api/config')).forEach((r) => r.flush(config));
  TestBed.flushEffects();
}

/** Cube plein de `size` mm, en STL binaire. */
export function stlCube(size: number): ArrayBuffer {
  const [a, b] = [-size / 2, size / 2];
  const quads = [
    [[a, a, 0], [a, b, 0], [b, b, 0], [b, a, 0]], [[a, a, size], [b, a, size], [b, b, size], [a, b, size]],
    [[a, a, 0], [b, a, 0], [b, a, size], [a, a, size]], [[b, b, 0], [a, b, 0], [a, b, size], [b, b, size]],
    [[a, b, 0], [a, a, 0], [a, a, size], [a, b, size]], [[b, a, 0], [b, b, 0], [b, b, size], [b, a, size]],
  ];
  const triangles = quads.flatMap(([p, q, r, s]) => [[p, q, r], [p, r, s]]);
  const view = new DataView(new ArrayBuffer(84 + triangles.length * 50));
  view.setUint32(80, triangles.length, true);
  triangles.forEach((tri, t) => tri.flat().forEach((v, k) => view.setFloat32(84 + t * 50 + 12 + k * 4, v, true)));
  return view.buffer;
}

/** Maillage brut du même cube (9 nombres par triangle), posé sur z = 0. */
export function cubePositions(size: number): Float32Array {
  const view = new DataView(stlCube(size));
  const out = new Float32Array(12 * 9);
  for (let t = 0; t < 12; t++) for (let k = 0; k < 9; k++) out[t * 9 + k] = view.getFloat32(84 + t * 50 + 12 + k * 4, true);
  return out;
}

export const wait = (ms: number): Promise<void> => new Promise((resolve) => setTimeout(resolve, ms));
