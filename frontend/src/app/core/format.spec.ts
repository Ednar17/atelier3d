import { decimal, duration, euro } from './format';

describe('format', () => {
  it('euro affiche des centimes en euros à la française', () => {
    expect(euro(895).replace(/\s/g, ' ')).toBe('8,95 €');
    expect(euro(0).replace(/\s/g, ' ')).toBe('0,00 €');
    expect(euro(123456).replace(/\s/g, ' ')).toBe('1 234,56 €');
  });

  it('duration affiche des minutes puis des heures', () => {
    expect(duration(30)).toBe('1 min');
    expect(duration(45 * 60)).toBe('45 min');
    expect(duration(3600 + 5 * 60)).toBe('1 h 05');
  });

  it('decimal utilise la virgule', () => {
    expect(decimal(25.83)).toBe('25,8');
    expect(decimal(1.24, 2)).toBe('1,24');
  });
});
