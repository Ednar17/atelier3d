// Contrats échangés avec l'API FastAPI (voir backend/app/schemas.py).

export interface Technology { id: string; label: string; enabled: boolean; note: string }
/** Matière et sa fiche conseil (textes du gérant, vides s'il n'a rien écrit). */
export interface Material { id: string; name: string; density: number; note: string; uses: string; strength: string; heat: string; look: string }
export interface Quality { id: string; label: string; layer: number }
export interface Color { id: string; name: string; hex: string }
export interface Product { id: string; name: string; category: string; priceCents: number; icon: string; description: string }

/** Règles de vente publiques : modes de livraison, TVA, paiement en ligne. */
export interface Sale {
  leadDays: number; pickup: boolean; shipping: boolean; freeShippingOverCents: number; vatMode: string; vatRate: number; paymentEnabled: boolean;
}
/** Textes de l'atelier ; pages : page légale → rédigée par le gérant ? */
export interface Site {
  about: string; contactEmail: string; contactPhone: string; contactAddress: string; sellerName: string;
  pages: Record<string, boolean>;
}
export interface Photo { id: number; url: string; alt: string; caption: string; material: string }
/** Page légale : rédigée (content) ou gabarit à compléter (sections). */
export interface Page { slug: string; title: string; content: string; complete: boolean; sections: string[] }
export interface AppConfig {
  site: Site;
  gallery: Photo[];
  sale: Sale;
  bed: [number, number, number];
  minUnitCents: number;
  technologies: Technology[];
  materials: Material[];
  qualities: Quality[];
  colors: Color[];
  products: Product[];
}

export interface GeometryMetrics { volume: number; area: number; height: number; supportVolume: number }
export interface PrintOptions { material: string; quality: string; color: string; infill: number; withSupports: boolean }
export interface PrintQuoteRequest { geometry: GeometryMetrics; options: PrintOptions; qty: number }

export interface PrintEstimate {
  grams: number; supportGrams: number; seconds: number; layers: number;
  materialCents: number; machineCents: number; supportCents: number; setupCents: number;
  discount: number; unitCents: number; totalCents: number; leadDays: number;
}

// Ce qui part au serveur à la commande : des références et des quantités, jamais de prix.
export type OrderItem =
  | { type: 'product'; id: string; color: string; qty: number }
  | { type: 'print'; name: string; geometry: GeometryMetrics; options: PrintOptions; qty: number; transform?: Transform };
/** Orientation (degrés, ordre X, Y, Z) et échelle (unité comprise) du fichier d'origine, pour le tranchage. */
export interface Transform { rotation: [number, number, number]; scale: number }

/** Comment recontacter le client. */
export interface Contact { email: string; name: string }
export type DeliveryMode = 'pickup' | 'shipping';
/** Adresse de livraison, demandée pour un envoi seulement (jamais gardée dans le navigateur). */
export interface Address { name: string; line1: string; line2: string; postcode: string; city: string; country: string }
export interface Delivery { mode: DeliveryMode; address?: Address }
/** Détail de TVA calculé par le serveur (mention : franchise en base). */
export interface Vat { mode: string; rate: number; htCents: number; vatCents: number; ttcCents: number; mention: string }

export interface OrderLine {
  type: 'product' | 'print'; name: string; details: string; qty: number;
  unitCents: number; feeCents: number; totalCents: number; verified: boolean;
}
export interface OrderQuote {
  lines: OrderLine[]; itemsCents: number; deliveryMode: DeliveryMode; shippingCents: number; weightGrams: number;
  totalCents: number; vat: Vat; leadDays: number; currency: 'EUR'; needsReview: boolean;
}
/** uploadToken : jeton d'envoi des fichiers 3D de la commande (absent s'il n'y a rien à envoyer). */
export interface OrderCreated extends OrderQuote { id: string; status: string; uploadToken?: string | null; trackingToken: string }
/** Page de suivi publique : ni e-mail, ni nom, ni note interne. */
export interface Tracking {
  number: string; status: string; label: string; createdAt: string; lines: OrderLine[]; totalCents: number;
  currency: string; trackingNumber: string; history: { status: string; label: string; at: string }[];
  deliveryMode: DeliveryMode; shippingCents: number; vatCents: number; invoice: boolean; canPay: boolean; payNote?: string;
}
export interface Party { name: string; address: string; siret: string; vatNumber: string }
export interface Invoice {
  number: string; date: string; order: string; seller: Party; customer: Party; lines: OrderLine[];
  deliveryMode: DeliveryMode; shippingCents: number; vat: Vat; totalCents: number; currency: string;
}
