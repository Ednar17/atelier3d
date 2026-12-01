// Description des champs modifiables de chaque type de catalogue, et conversions entre ce
// que l'administrateur saisit (euros, pourcentages) et ce que l'API attend (centimes, taux).
// Fonctions pures : testées sans navigateur.
import { AdminItem, AdminKind } from '../services/admin.service';

export type FieldType = 'text' | 'number' | 'euro' | 'color' | 'icon' | 'bool';
export interface FieldDef { key: string; label: string; type: FieldType; step?: number; wide?: boolean }
export interface KindDef { kind: AdminKind; label: string; singular: string; fields: FieldDef[] }

export const KINDS: KindDef[] = [
  { kind: 'products', label: 'Produits', singular: 'un produit', fields: [
    { key: 'name', label: 'Nom', type: 'text', wide: true },
    { key: 'category', label: 'Catégorie', type: 'text' },
    { key: 'priceCents', label: 'Prix (€)', type: 'euro' },
    { key: 'icon', label: 'Pictogramme', type: 'icon' },
    { key: 'description', label: 'Description', type: 'text', wide: true },
    { key: 'weightGrams', label: 'Poids (g)', type: 'number', step: 1 },
    { key: 'active', label: 'En vente', type: 'bool' },
  ] },
  { kind: 'materials', label: 'Matières', singular: 'une matière', fields: [
    { key: 'name', label: 'Nom', type: 'text' },
    { key: 'pricePerKgCents', label: 'Prix au kilo (€)', type: 'euro' },
    { key: 'density', label: 'Densité (g/cm³)', type: 'number', step: 0.01 },
    { key: 'speedFactor', label: 'Vitesse relative', type: 'number', step: 0.05 },
    { key: 'note', label: 'Description', type: 'text', wide: true },
    { key: 'uses', label: 'Usages', type: 'text', wide: true },
    { key: 'strength', label: 'Résistance', type: 'text' },
    { key: 'heat', label: 'Tenue à la chaleur', type: 'text' },
    { key: 'look', label: 'Aspect', type: 'text' },
  ] },
  { kind: 'qualities', label: 'Qualités', singular: 'une qualité', fields: [
    { key: 'label', label: 'Libellé', type: 'text', wide: true },
    { key: 'layer', label: 'Hauteur de couche (mm)', type: 'number', step: 0.01 },
  ] },
  { kind: 'colors', label: 'Couleurs', singular: 'une couleur', fields: [
    { key: 'name', label: 'Nom', type: 'text' },
    { key: 'hex', label: 'Teinte', type: 'color' },
  ] },
];

/** « 12,50 » ou « 12.5 » → 1250 centimes ; null si ce n'est pas un montant. */
export function eurosToCents(text: string | number): number | null {
  const value = toNumber(text);
  return value !== null && value >= 0 ? Math.round(value * 100) : null;
}

/** « 1,5 » → 1.5 ; null pour un champ vide ou illisible (qui ne doit jamais devenir 0 en silence). */
export function toNumber(text: string | number): number | null {
  const clean = String(text).trim().replace(/\s/g, '').replace(',', '.');
  const value = Number(clean);
  return clean !== '' && Number.isFinite(value) ? value : null;
}

/** 1250 → « 12.50 » (format attendu par un champ numérique). */
export const centsToEuros = (cents: number): string => (cents / 100).toFixed(2);

/** « Dessous de verre » → « dessous-de-verre » : identifiant accepté par l'API ([a-z0-9-]). */
export function slugify(text: string): string {
  return text.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 64);
}

/** Valeur de départ d'un champ pour une nouvelle ligne. */
export function emptyValue(field: FieldDef): string | number | boolean {
  if (field.type === 'bool') return true;
  if (field.type === 'color') return '#ff6a1a';
  if (field.type === 'euro') return 0;
  if (field.key === 'speedFactor') return 1;
  if (field.key === 'density') return 1.24;
  if (field.key === 'layer') return 0.2;
  if (field.key === 'weightGrams') return 100;
  return '';
}

export function emptyItem(def: KindDef): AdminItem {
  return { id: '', position: 0, ...Object.fromEntries(def.fields.map((f) => [f.key, emptyValue(f)])) };
}

/** Corps envoyé à l'API : uniquement les champs du type, sans l'identifiant (il est dans l'URL). */
export function toBody(def: KindDef, item: AdminItem): Record<string, unknown> {
  return Object.fromEntries(def.fields.map((f) => [f.key, item[f.key]]));
}

/** Message lisible à partir d'une réponse d'erreur de l'API. */
export function errorMessage(status: number, body: unknown): string {
  const data = (body ?? {}) as { error?: unknown; fields?: unknown };
  if (status === 0) return 'Serveur injoignable. Réessayez dans un instant.';
  if (status === 401) return 'Session expirée : reconnectez-vous.';
  if (status === 429) return 'Trop de tentatives. Patientez une minute.';
  if (status === 403 && typeof data.error === 'string' && data.error.startsWith('Mot de passe actuel')) return data.error;
  if (status === 422 && Array.isArray(data.fields) && data.fields.length) return `Saisie refusée : ${data.fields.join(', ')}.`;
  return typeof data.error === 'string' && data.error ? data.error : 'Enregistrement impossible.';
}
