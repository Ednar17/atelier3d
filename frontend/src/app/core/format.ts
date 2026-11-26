const EUR = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' });

/** 895 → « 8,95 € » */
export const euro = (cents: number): string => EUR.format(cents / 100);

/** 5460 → « 1 h 31 » */
export function duration(seconds: number): string {
  const m = Math.max(1, Math.round(seconds / 60));
  const h = Math.floor(m / 60);
  return h ? `${h} h ${String(m % 60).padStart(2, '0')}` : `${m} min`;
}

/** 25.83 → « 25,8 » */
export const decimal = (v: number, digits = 1): string => v.toFixed(digits).replace('.', ',');
