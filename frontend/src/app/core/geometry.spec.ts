import * as THREE from 'three';
import { analyze, autoOrient, centerInPlace, openEdges, orientationChoices, outsideBed, thickness, transform } from './geometry';

// ── Maillages d'essai construits à la main ──
function box(x0: number, y0: number, z0: number, x1: number, y1: number, z1: number): Float32Array {
  const quads = [
    [[x0, y0, z0], [x0, y1, z0], [x1, y1, z0], [x1, y0, z0]], // dessous
    [[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]], // dessus
    [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]], // avant
    [[x0, y1, z0], [x0, y1, z1], [x1, y1, z1], [x1, y1, z0]], // arrière
    [[x0, y0, z0], [x0, y0, z1], [x0, y1, z1], [x0, y1, z0]], // gauche
    [[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]], // droite
  ];
  const out: number[] = [];
  for (const [a, b, c, d] of quads) out.push(...a, ...b, ...c, ...a, ...c, ...d);
  return new Float32Array(out);
}
const concat = (...parts: Float32Array[]) => {
  const out = new Float32Array(parts.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
};
/** Un « T » debout : pied 12×24×40 surmonté d'un chapeau 60×24×10. */
const tee = () => concat(box(-6, -12, 0, 6, 12, 40), box(-30, -12, 40, 30, 12, 50));
const TEE_SUPPORT = (60 * 24 - 12 * 24) * 40;

const IDENTITY = new THREE.Matrix4().elements;
const rot = (axis: [number, number, number], deg: number) =>
  new THREE.Matrix4().makeRotationAxis(new THREE.Vector3(...axis), (deg * Math.PI) / 180).elements;
const placed = (mesh: Float32Array, e: ArrayLike<number> = IDENTITY, scale = 1) => transform(centerInPlace(mesh), e, scale);

describe('geometry', () => {
  it('centerInPlace recentre la boîte englobante sur l’origine', () => {
    const p = centerInPlace(box(10, 20, 30, 14, 26, 38));
    expect(Math.min(...p)).toBe(-4);
    expect(Math.max(...p)).toBe(4);
  });

  it('transform pose la pièce sur le plateau et la centre en XY', () => {
    const { pos, size } = placed(box(5, 5, 5, 15, 25, 35));
    expect(size.map(Math.round)).toEqual([10, 20, 30]);
    let minZ = Infinity, sumX = 0, sumY = 0;
    for (let i = 0; i < pos.length; i += 3) { minZ = Math.min(minZ, pos[i + 2]); sumX += pos[i]; sumY += pos[i + 1]; }
    expect(minZ).toBeCloseTo(0, 5);
    expect(sumX).toBeCloseTo(0, 3);
    expect(sumY).toBeCloseTo(0, 3);
  });

  it('une rotation de 90° autour de X échange hauteur et profondeur', () => {
    const { size } = placed(box(0, 0, 0, 10, 20, 30), rot([1, 0, 0], 90));
    expect(size[0]).toBeCloseTo(10, 3);
    expect(size[1]).toBeCloseTo(30, 3);
    expect(size[2]).toBeCloseTo(20, 3);
  });

  it('l’échelle multiplie les dimensions et le volume varie au cube', () => {
    const a = placed(box(-5, -5, 0, 5, 5, 10)), b = placed(box(-5, -5, 0, 5, 5, 10), IDENTITY, 2);
    expect(b.size[0]).toBeCloseTo(20, 3);
    expect(analyze(b.pos, b.size).volume).toBeCloseTo(8 * analyze(a.pos, a.size).volume, 1);
  });

  it('calcule le volume et la surface exacts d’un pavé', () => {
    const { pos, size } = placed(box(0, 0, 0, 10, 20, 30));
    const a = analyze(pos, size);
    expect(a.volume).toBeCloseTo(6000, 1);
    expect(a.area).toBeCloseTo(2 * (10 * 20 + 10 * 30 + 20 * 30), 1);
  });

  it('un cube posé à plat ne demande aucun support', () => {
    const { pos, size } = placed(box(-10, -10, 0, 10, 10, 20));
    const a = analyze(pos, size);
    expect(a.columns.length).toBe(0);
    expect(a.supportVolume).toBe(0);
    expect(a.flags.some(Boolean)).withContext('la face posée sur le plateau n’est pas un surplomb').toBeFalse();
  });

  it('le T debout reçoit des supports du plateau jusqu’au chapeau, jamais à travers le pied', () => {
    const { pos, size } = placed(tee());
    const a = analyze(pos, size);
    expect(Math.abs(a.supportVolume - TEE_SUPPORT)).toBeLessThan(TEE_SUPPORT * 0.06);
    expect(a.columns.length).toBeGreaterThan(0);
    for (let i = 0; i < a.columns.length; i += 4) {
      expect(a.columns[i + 2]).toBeCloseTo(0, 3);
      expect(a.columns[i + 3]).toBeCloseTo(40, 2);
      expect(Math.abs(a.columns[i])).toBeGreaterThan(6);
    }
    expect(a.flags.some(Boolean)).toBeTrue();
  });

  it('le T retourné (chapeau en bas) ne demande plus de support', () => {
    const { pos, size } = placed(tee(), rot([1, 0, 0], 180));
    expect(analyze(pos, size).supportVolume).toBe(0);
  });

  it('un support s’arrête sur la matière située dessous, pas sur le plateau', () => {
    const { pos, size } = placed(concat(box(-10, -10, 0, 10, 10, 5), box(-10, -10, 15, 10, 10, 20)));
    const a = analyze(pos, size);
    expect(a.columns.length).toBeGreaterThan(0);
    for (let i = 0; i < a.columns.length; i += 4) {
      expect(a.columns[i + 2]).toBeCloseTo(5, 2);
      expect(a.columns[i + 3]).toBeCloseTo(15, 2);
    }
    expect(Math.abs(a.supportVolume - 4000)).toBeLessThan(4000 * 0.06);
  });

  it('l’angle seuil décide si une pente est un surplomb', () => {
    // Coin dont la face inclinée fait 30° avec la verticale : toléré à 45°, supporté à 20°.
    const t = Math.tan((30 * Math.PI) / 180) * 20;
    const wedge = new Float32Array([
      0, 0, 0, 0, 10, 0, 0, 0, 20, 0, 10, 0, 0, 10, 20, 0, 0, 20,       // dos vertical
      0, 0, 0, 0, 0, 20, t, 0, 20, 0, 10, 0, t, 10, 20, 0, 10, 20,      // flancs
      0, 0, 20, 0, 10, 20, t, 10, 20, 0, 0, 20, t, 10, 20, t, 0, 20,    // dessus
      0, 0, 0, t, 0, 20, t, 10, 20, 0, 0, 0, t, 10, 20, 0, 10, 0,       // pente en surplomb
    ]);
    // Les triangles ci-dessus sont décrits vus de l'intérieur : on inverse leur sens pour que les normales sortent.
    for (let t = 0; t < wedge.length; t += 9)
      for (let k = 0; k < 3; k++) [wedge[t + 3 + k], wedge[t + 6 + k]] = [wedge[t + 6 + k], wedge[t + 3 + k]];
    const { pos, size } = placed(wedge);
    expect(analyze(pos, size).volume).toBeCloseTo((t * 20 * 10) / 2, 1);
    expect(analyze(pos, size, 45).columns.length).toBe(0);
    expect(analyze(pos, size, 20).columns.length).toBeGreaterThan(0);
  });

  it('autoOrient trouve une orientation sans support pour le T', () => {
    const base = centerInPlace(tee());
    const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(...autoOrient(base, 45)), new THREE.Vector3(0, 0, -1));
    const { pos, size } = transform(base, new THREE.Matrix4().makeRotationFromQuaternion(q).elements, 1);
    expect(analyze(pos, size).supportVolume).toBe(0);
  });

  it('autoOrient couche une plaque à plat plutôt que sur la tranche', () => {
    const down = autoOrient(centerInPlace(box(0, 0, 0, 100, 2, 100)), 45);
    expect(Math.abs(Math.round(down[1]))).toBe(1);
  });

  it('un maillage dégénéré ne fait pas planter l’analyse', () => {
    const a = analyze(new Float32Array([0, 0, 0, 1, 0, 0, 2, 0, 0]), [2, 0, 0]);
    expect(a.volume).toBe(0);
    expect(a.columns.length).toBe(0);
  });

  it('analyse 200 000 triangles en moins d’une seconde', () => {
    // 129 × 129 petits plots de 1 mm répartis sur le plateau, chacun surmonté d'un chapeau en surplomb.
    const side = 129, parts: Float32Array[] = [];
    for (let i = 0; i < side; i++)
      for (let j = 0; j < side; j++) {
        const x = (i - side / 2) * 2, y = (j - side / 2) * 2;
        parts.push(box(x, y, 0, x + 1, y + 1, 5));
      }
    const big = concat(...parts);
    expect(big.length / 9).toBeGreaterThan(199_000);
    const { pos, size } = placed(big);
    const start = performance.now();
    const a = analyze(pos, size);
    expect(performance.now() - start).toBeLessThan(1000);
    expect(a.volume).toBeCloseTo(side * side * 5, -1);
  });
});

describe('orientation automatique — cas limites', () => {
  it('ignore un triangle dégénéré (surface nulle) et garde un angle de 45° par défaut', () => {
    const flat = [0, 0, 0, 10, 0, 0, 0, 10, 0];
    const degenerate = [5, 5, 5, 5, 5, 5, 5, 5, 5];
    const down = autoOrient(new Float32Array([...flat, ...degenerate]));
    expect(down.every(Number.isFinite)).toBeTrue();
    expect(Math.hypot(...down)).toBeCloseTo(1, 5);
  });
});

describe('contrôle du maillage', () => {
  it('ne trouve aucune arête ouverte sur un volume fermé, même fait de plusieurs pièces', () => {
    expect(openEdges(box(0, 0, 0, 10, 10, 10))).toBe(0);
    expect(openEdges(tee())).toBe(0);
  });

  it('compte les arêtes laissées ouvertes par un triangle manquant', () => {
    expect(openEdges(box(0, 0, 0, 10, 10, 10).slice(9))).toBe(3);
  });

  it('ignore un triangle écrasé, qui ne ferme ni n’ouvre rien', () => {
    const flat = new Float32Array([0, 0, 0, 0, 0, 0, 5, 5, 5]);
    expect(openEdges(concat(box(0, 0, 0, 10, 10, 10), flat))).toBe(0);
  });

  it('soude les sommets à la tolérance demandée', () => {
    const cube = box(0, 0, 0, 10, 10, 10);
    cube[0] += 0.0002;                               // bruit d'arrondi d'un export
    expect(openEdges(cube)).toBe(0);
    expect(openEdges(cube, 1e-5)).toBeGreaterThan(0);
  });

  it('renonce au-delà de la taille maximale plutôt que de figer le navigateur', () => {
    expect(openEdges(box(0, 0, 0, 10, 10, 10), 1e-3, 11)).toBeNull();
  });
});

describe('axe 9 : dépassement, parois fines, orientations comparées', () => {
  const cube = (s: number) => box(-s / 2, -s / 2, 0, s / 2, s / 2, s);
  it('repère les triangles qui sortent du volume de la machine', () => {
    const { pos } = transform(tee(), IDENTITY, 1);                 // 60 × 24 × 50
    expect(outsideBed(pos, [256, 256, 256]).every((v) => v === 0)).toBeTrue();
    const wide = outsideBed(pos, [40, 256, 256]);
    expect(wide.slice(0, 12).every((v) => v === 0)).withContext('le pied tient').toBeTrue();
    expect(wide.slice(12).some((v) => v === 1)).withContext('le chapeau dépasse').toBeTrue();
    expect(outsideBed(pos, [256, 256, 45]).some((v) => v === 1)).withContext('trop haute').toBeTrue();
    expect(outsideBed(pos, [256, 20, 256]).some((v) => v === 1)).withContext('trop profonde').toBeTrue();
  });

  it('mesure l’épaisseur locale : une plaque de 0,5 mm est fine, un cube de 20 mm ne l’est pas', () => {
    const plate = box(-20, -20, 0, 20, 20, 0.5);
    const thin = thickness(plate);
    expect(thin.sampled).toBeFalse();
    expect(Math.min(...thin.values)).toBeCloseTo(0.5, 3);
    const thick = thickness(cube(20));
    expect(Math.min(...thick.values)).toBeCloseTo(20, 3);
  });

  it('version allégée : au-delà du budget, seul un échantillon des faces est mesuré', () => {
    const t = thickness(cube(20), 10);
    expect(t.sampled).toBeTrue();
    expect(t.values.some((v) => v === Infinity)).toBeTrue();
    expect(Number.isFinite(t.values[0])).toBeTrue();
  });

  it('ignore les triangles écrasés et les rayons qui ne rencontrent rien', () => {
    const flat = new Float32Array([0, 0, 0, 1, 0, 0, 2, 0, 0, ...cube(10)]);
    const t = thickness(flat);
    expect(t.values[0]).toBe(Infinity);
    const single = thickness(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]));
    expect(single.values[0]).toBe(Infinity);
  });

  it('propose des orientations distinctes : la moins chère, la plus solide, la plus belle', () => {
    // Un champignon : retourné sur son chapeau, aucun support (50 mm de haut) ; couché, il n'a plus
    // que 40 mm de haut mais son pied est en l'air.
    const base = centerInPlace(concat(box(-5, -5, 0, 5, 5, 40), box(-20, -20, 40, 20, 20, 50)));
    const choices = orientationChoices(base);
    expect(choices[0].kind).toBe('cheap');
    const strong = choices.find((c) => c.kind === 'strong')!;
    expect(Math.abs(strong.down[2])).toBeLessThan(1e-9);           // couché
    const keys = choices.map((c) => c.down.join());
    expect(new Set(keys).size).toBe(keys.length);                  // jamais deux fois la même
    expect(choices.length).toBeGreaterThanOrEqual(2);
  });

  it('une pièce simple peut n’avoir qu’une seule orientation à proposer', () => {
    expect(orientationChoices(centerInPlace(box(-5, -5, 0, 5, 5, 80))).length).toBe(1);
  });
});
