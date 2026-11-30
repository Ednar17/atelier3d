// Contrats échangés avec l'API FastAPI (voir backend/app/schemas.py).

export interface Technology { id: string; label: string; enabled: boolean; note: string }
export interface Material { id: string; name: string; density: number; note: string }
export interface Quality { id: string; label: string; layer: number }
export interface Color { id: string; name: string; hex: string }
export interface Product { id: string; name: string; category: string; priceCents: number; icon: string; description: string }

export interface AppConfig {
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
  discount: number; unitCents: number; totalCents: number;
}

// Ce qui part au serveur à la commande : des références et des quantités, jamais de prix.
export type OrderItem =
  | { type: 'product'; id: string; color: string; qty: number }
  | { type: 'print'; name: string; geometry: GeometryMetrics; options: PrintOptions; qty: number };

/** Comment recontacter le client : seule donnée personnelle demandée. */
export interface Contact { email: string; name: string }

export interface OrderLine {
  type: 'product' | 'print'; name: string; details: string; qty: number;
  unitCents: number; feeCents: number; totalCents: number; verified: boolean;
}
export interface OrderQuote { lines: OrderLine[]; totalCents: number; currency: 'EUR'; needsReview: boolean }
/** uploadToken : jeton d'envoi des fichiers 3D de la commande (absent s'il n'y a rien à envoyer). */
export interface OrderCreated extends OrderQuote { id: string; status: string; uploadToken?: string | null; trackingToken: string }
/** Page de suivi publique : ni e-mail, ni nom, ni note interne. */
export interface Tracking {
  number: string; status: string; label: string; createdAt: string; lines: OrderLine[]; totalCents: number;
  currency: string; trackingNumber: string; history: { status: string; label: string; at: string }[];
}
