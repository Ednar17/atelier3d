import { KINDS, centsToEuros, emptyItem, emptyValue, errorMessage, eurosToCents, slugify, toBody, toNumber } from './admin-fields';

describe('administration — conversions', () => {
  it('convertit une saisie en euros vers des centimes entiers', () => {
    expect(eurosToCents('12,50')).toBe(1250);
    expect(eurosToCents('12.5')).toBe(1250);
    expect(eurosToCents(' 1 234,56 ')).toBe(123456);
    expect(eurosToCents(7)).toBe(700);
    expect(eurosToCents('0')).toBe(0);
    expect(eurosToCents('8.996')).toBe(900);          // arrondi au centime
  });

  it('refuse ce qui n’est pas un montant positif', () => {
    for (const bad of ['abc', '-5', '', '   ', 'NaN', '1e999', '12€']) {
      expect(eurosToCents(bad)).withContext(`« ${bad} »`).toBeNull();
    }
    // Un champ vidé ne doit jamais devenir « 0 » sans que le gérant l'ait voulu.
    expect(toNumber('')).toBeNull();
    expect(toNumber('1,5')).toBe(1.5);
    expect(toNumber(-2)).toBe(-2);
  });

  it('affiche des centimes en euros pour un champ numérique', () => {
    expect(centsToEuros(1250)).toBe('12.50');
    expect(centsToEuros(5)).toBe('0.05');
    expect(centsToEuros(0)).toBe('0.00');
  });

  it('fabrique un identifiant accepté par le serveur à partir d’un nom', () => {
    expect(slugify('Dessous de verre')).toBe('dessous-de-verre');
    expect(slugify('  Boîte à Clés (été) n°2 !')).toBe('boite-a-cles-ete-n-2');
    expect(slugify('Ultra — 0,08 mm')).toBe('ultra-0-08-mm');
    expect(slugify('***')).toBe('');
    expect(slugify('x'.repeat(100)).length).toBe(64);
    expect(slugify('<script>alert(1)</script>')).toMatch(/^[a-z0-9-]+$/);
  });
});

describe('administration — description des champs', () => {
  it('propose les quatre types de catalogue, chacun avec ses champs', () => {
    expect(KINDS.map((k) => k.kind)).toEqual(['products', 'materials', 'qualities', 'colors']);
    for (const def of KINDS) expect(def.fields.length).withContext(def.kind).toBeGreaterThan(1);
  });

  it('prépare une ligne vide avec des valeurs de départ plausibles', () => {
    const [products, materials, qualities, colors] = KINDS.map(emptyItem);
    expect(products).toEqual(jasmine.objectContaining({ id: '', name: '', priceCents: 0, active: true, icon: '' }));
    expect(materials).toEqual(jasmine.objectContaining({ density: 1.24, speedFactor: 1, pricePerKgCents: 0 }));
    expect(qualities).toEqual(jasmine.objectContaining({ label: '', layer: 0.2 }));
    expect(colors['hex']).toMatch(/^#[0-9a-f]{6}$/);
    expect(emptyValue({ key: 'autre', label: 'Autre', type: 'number' })).toBe('');
  });

  it('n’envoie au serveur que les champs du type, sans identifiant ni champ parasite', () => {
    const def = KINDS.find((k) => k.kind === 'colors')!;
    const body = toBody(def, { id: 'noir', position: 3, name: 'Noir', hex: '#000000', priceCents: 1 });
    expect(body).toEqual({ name: 'Noir', hex: '#000000' });
  });
});

describe('administration — messages d’erreur', () => {
  it('traduit chaque situation en phrase claire', () => {
    expect(errorMessage(0, null)).toContain('Serveur injoignable');
    expect(errorMessage(401, { error: 'Connexion requise.' })).toContain('Session expirée');
    expect(errorMessage(429, {})).toContain('Trop de tentatives');
    expect(errorMessage(403, { error: 'Mot de passe actuel incorrect.' })).toBe('Mot de passe actuel incorrect.');
    expect(errorMessage(403, { error: 'Origine refusée.' })).toBe('Origine refusée.');
    expect(errorMessage(422, { error: 'Requête invalide.', fields: ['priceCents', 'name'] })).toBe('Saisie refusée : priceCents, name.');
    expect(errorMessage(422, { error: 'Requête invalide.', fields: [] })).toBe('Requête invalide.');
    expect(errorMessage(409, { error: 'Impossible de supprimer le dernier élément.' })).toBe('Impossible de supprimer le dernier élément.');
    expect(errorMessage(500, undefined)).toBe('Enregistrement impossible.');
    expect(errorMessage(500, { error: 42 })).toBe('Enregistrement impossible.');
  });
});
