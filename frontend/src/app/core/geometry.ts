// Calculs géométriques sur un maillage « soupe de triangles »
// (Float32Array, 9 nombres par triangle). Repère : Z vers le haut, plateau en Z = 0.
// Aucune dépendance : ces fonctions pures se testent sans navigateur ni Angular.

export type Vec3 = [number, number, number];

export interface Analysis {
  volume: number;         // mm³
  area: number;           // mm²
  flags: Uint8Array;      // 1 par triangle en surplomb
  columns: number[];      // x, y, zBas, zHaut par colonne de support
  cell: number;           // pas de la grille de supports en mm
  supportVolume: number;  // mm³ (enveloppe)
}

const MIN_H = 0.3; // en dessous, une face est considérée posée sur le plateau

/** Recentre le maillage sur l'origine (modifie le tableau). */
export function centerInPlace(pos: Float32Array): Float32Array {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < pos.length; i += 3)
    for (let k = 0; k < 3; k++) {
      const v = pos[i + k];
      if (v < min[k]) min[k] = v;
      if (v > max[k]) max[k] = v;
    }
  const c = [0, 1, 2].map((k) => (min[k] + max[k]) / 2);
  for (let i = 0; i < pos.length; i += 3) {
    pos[i] -= c[0];
    pos[i + 1] -= c[1];
    pos[i + 2] -= c[2];
  }
  return pos;
}

/**
 * Applique rotation (matrice 4x4, colonnes d'abord, comme three.js) + échelle,
 * puis centre en XY et pose le point le plus bas sur le plateau.
 */
export function transform(base: Float32Array, e: ArrayLike<number>, scale: number): { pos: Float32Array; size: Vec3 } {
  const out = new Float32Array(base.length);
  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
  for (let i = 0; i < base.length; i += 3) {
    const x = base[i] * scale, y = base[i + 1] * scale, z = base[i + 2] * scale;
    const X = e[0] * x + e[4] * y + e[8] * z;
    const Y = e[1] * x + e[5] * y + e[9] * z;
    const Z = e[2] * x + e[6] * y + e[10] * z;
    out[i] = X; out[i + 1] = Y; out[i + 2] = Z;
    if (X < minX) minX = X;
    if (X > maxX) maxX = X;
    if (Y < minY) minY = Y;
    if (Y > maxY) maxY = Y;
    if (Z < minZ) minZ = Z;
    if (Z > maxZ) maxZ = Z;
  }
  const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
  for (let i = 0; i < out.length; i += 3) {
    out[i] -= cx; out[i + 1] -= cy; out[i + 2] -= minZ;
  }
  return { pos: out, size: [maxX - minX, maxY - minY, maxZ - minZ] };
}

/**
 * Volume, surface, faces en surplomb et colonnes de support.
 *
 * Supports : chaque triangle est projeté sur une grille XY (coût linéaire, sans lancer
 * de rayons). Dans chaque case on obtient les surfaces traversées de bas en haut ; toute
 * surface tournée vers le bas au-delà de l'angle seuil reçoit une colonne qui descend
 * jusqu'à la surface située dessous, ou jusqu'au plateau.
 */
export function analyze(pos: Float32Array, size: Vec3, overhangDeg = 45): Analysis {
  const n = pos.length / 9;
  const sinT = Math.sin((overhangDeg * Math.PI) / 180);
  const flags = new Uint8Array(n);
  const cell = Math.min(4, Math.max(0.4, Math.max(size[0], size[1]) / 100));
  const nx = Math.max(1, Math.ceil(size[0] / cell));
  const ny = Math.max(1, Math.ceil(size[1] / cell));
  const x0 = -size[0] / 2, y0 = -size[1] / 2;
  const cells: (number[] | undefined)[] = new Array(nx * ny);
  let vol = 0, area = 0;

  for (let t = 0; t < n; t++) {
    const o = t * 9;
    const ax = pos[o], ay = pos[o + 1], az = pos[o + 2];
    const bx = pos[o + 3], by = pos[o + 4], bz = pos[o + 5];
    const cx = pos[o + 6], cy = pos[o + 7], cz = pos[o + 8];
    const ux = bx - ax, uy = by - ay, uz = bz - az;
    const wx = cx - ax, wy = cy - ay, wz = cz - az;
    const nX = uy * wz - uz * wy, nY = uz * wx - ux * wz, nZ = ux * wy - uy * wx;
    const len = Math.hypot(nX, nY, nZ);
    if (len === 0) continue;
    area += len / 2;
    vol += (ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)) / 6;
    const nz = nZ / len;
    if (-nz > sinT && (az + bz + cz) / 3 > MIN_H) flags[t] = 1;
    if (Math.abs(nZ) < 1e-9) continue; // face verticale : rien à projeter

    const i0 = Math.max(0, Math.ceil((Math.min(ax, bx, cx) - x0) / cell - 0.5));
    const i1 = Math.min(nx - 1, Math.floor((Math.max(ax, bx, cx) - x0) / cell - 0.5));
    const j0 = Math.max(0, Math.ceil((Math.min(ay, by, cy) - y0) / cell - 0.5));
    const j1 = Math.min(ny - 1, Math.floor((Math.max(ay, by, cy) - y0) / cell - 0.5));
    for (let j = j0; j <= j1; j++) {
      const vy = y0 + (j + 0.5) * cell - ay;
      for (let i = i0; i <= i1; i++) {
        const vx = x0 + (i + 0.5) * cell - ax;
        const s = (vx * wy - vy * wx) / nZ;
        const r = (ux * vy - uy * vx) / nZ;
        if (s < 0 || r < 0 || s + r > 1) continue;
        (cells[j * nx + i] ??= []).push(az + s * uz + r * wz, nz);
      }
    }
  }

  const columns: number[] = [];
  let supportVolume = 0;
  for (let c = 0; c < cells.length; c++) {
    const h = cells[c];
    if (!h) continue;
    const m = h.length / 2;
    const order = Array.from({ length: m }, (_, k) => k).sort((a, b) => h[a * 2] - h[b * 2]);
    for (let k = 0; k < m; k++) {
      const z = h[order[k] * 2], nz = h[order[k] * 2 + 1];
      if (-nz <= sinT || z <= MIN_H) continue;
      const below = k > 0 ? h[order[k - 1] * 2] : 0;
      if (z - below < 0.25) continue;
      // Surface jumelle tournée vers le haut au même niveau = jonction interne, pas un surplomb.
      if (k + 1 < m && h[order[k + 1] * 2] - z < 0.05 && h[order[k + 1] * 2 + 1] > 0) continue;
      columns.push(x0 + ((c % nx) + 0.5) * cell, y0 + (Math.floor(c / nx) + 0.5) * cell, below, z);
      supportVolume += cell * cell * (z - below);
    }
  }

  return { volume: Math.abs(vol), area, flags, columns, cell, supportVolume };
}

/**
 * Cherche parmi 26 directions celle qui, placée vers le bas, demande le moins
 * de supports (à égalité : la pièce la moins haute). Renvoie la direction « bas »
 * dans le repère du maillage d'origine.
 */
export function autoOrient(base: Float32Array, overhangDeg = 45): Vec3 {
  const n = base.length / 9;
  const sinT = Math.sin((overhangDeg * Math.PI) / 180);
  const N = new Float32Array(n * 3), C = new Float32Array(n * 3);
  let totalArea = 0;
  for (let t = 0; t < n; t++) {
    const o = t * 9;
    const ux = base[o + 3] - base[o], uy = base[o + 4] - base[o + 1], uz = base[o + 5] - base[o + 2];
    const wx = base[o + 6] - base[o], wy = base[o + 7] - base[o + 1], wz = base[o + 8] - base[o + 2];
    N[t * 3] = uy * wz - uz * wy; N[t * 3 + 1] = uz * wx - ux * wz; N[t * 3 + 2] = ux * wy - uy * wx;
    for (let k = 0; k < 3; k++) C[t * 3 + k] = (base[o + k] + base[o + 3 + k] + base[o + 6 + k]) / 3;
    totalArea += Math.hypot(N[t * 3], N[t * 3 + 1], N[t * 3 + 2]) / 2;
  }

  const dirs: number[][] = [];
  for (let a = -1; a <= 1; a++)
    for (let b = -1; b <= 1; b++)
      for (let c = -1; c <= 1; c++) {
        const l = Math.hypot(a, b, c);
        if (l) dirs.push([a / l, b / l, c / l, Math.abs(a) + Math.abs(b) + Math.abs(c)]);
      }
  dirs.sort((p, q) => p[3] - q[3]); // les axes principaux d'abord

  let best: Vec3 = [0, 0, -1], bestScore = Infinity;
  for (const [dx, dy, dz] of dirs) {
    let lo = Infinity, hi = -Infinity;
    for (let i = 0; i < base.length; i += 3) {
      const p = base[i] * dx + base[i + 1] * dy + base[i + 2] * dz;
      if (p < lo) lo = p;
      if (p > hi) hi = p;
    }
    let score = 0;
    for (let t = 0; t < n; t++) {
      const nX = N[t * 3], nY = N[t * 3 + 1], nZ = N[t * 3 + 2];
      const len = Math.hypot(nX, nY, nZ);
      if (!len) continue;
      const dot = (nX * dx + nY * dy + nZ * dz) / len;
      if (dot <= sinT) continue;
      const h = hi - (C[t * 3] * dx + C[t * 3 + 1] * dy + C[t * 3 + 2] * dz);
      if (h > MIN_H) score += (len / 2) * dot * h;
    }
    score += 0.005 * totalArea * (hi - lo);
    if (score < bestScore - 1e-6) { bestScore = score; best = [dx, dy, dz]; }
  }
  return best;
}

/**
 * Compte les arêtes « ouvertes » : celles qui ne sont pas partagées par exactement deux
 * triangles. Zéro = maillage fermé (étanche), donc un volume fiable. Les sommets sont
 * soudés à la tolérance `eps` (mm), car une soupe de triangles répète chaque sommet.
 * Renvoie null au-delà de `maxTriangles` : le contrôle figerait le navigateur.
 */
export function openEdges(pos: Float32Array, eps = 1e-3, maxTriangles = 1_000_000): number | null {
  const n = pos.length / 9;
  if (n > maxTriangles) return null;
  const ids = new Map<string, number>();
  const idOf = (i: number): number => {
    const key = Math.round(pos[i] / eps) + ',' + Math.round(pos[i + 1] / eps) + ',' + Math.round(pos[i + 2] / eps);
    let id = ids.get(key);
    if (id === undefined) ids.set(key, (id = ids.size));
    return id;
  };
  const SPAN = n * 3 + 1; // majorant du nombre de sommets : une arête = un entier unique
  const uses = new Map<number, number>();
  for (let t = 0; t < n; t++) {
    const v = [idOf(t * 9), idOf(t * 9 + 3), idOf(t * 9 + 6)];
    if (v[0] === v[1] || v[1] === v[2] || v[0] === v[2]) continue; // triangle écrasé : il ne ferme rien
    for (let k = 0; k < 3; k++) {
      const a = v[k], b = v[(k + 1) % 3];
      const edge = Math.min(a, b) * SPAN + Math.max(a, b);
      uses.set(edge, (uses.get(edge) ?? 0) + 1);
    }
  }
  let open = 0;
  for (const count of uses.values()) if (count !== 2) open++;
  return open;
}

/**
 * Triangles qui sortent du volume d'impression (pièce centrée en XY, posée en Z = 0, comme
 * après `transform`). 1 par triangle dont un sommet dépasse : c'est ce qui est peint en rouge.
 */
export function outsideBed(pos: Float32Array, bed: Vec3): Uint8Array {
  const n = pos.length / 9;
  const out = new Uint8Array(n);
  const hx = bed[0] / 2 + 1e-3, hy = bed[1] / 2 + 1e-3, hz = bed[2] + 1e-3;
  for (let t = 0; t < n; t++)
    for (let v = 0; v < 3; v++) {
      const o = t * 9 + v * 3;
      if (Math.abs(pos[o]) > hx || Math.abs(pos[o + 1]) > hy || pos[o + 2] > hz) { out[t] = 1; break; }
    }
  return out;
}

export interface Thickness {
  /** Épaisseur mesurée sous chaque triangle (unité du maillage) ; Infinity = non mesuré ou rien en face. */
  values: Float32Array;
  /** Vrai si seule une partie des triangles a été mesurée (pièce trop détaillée pour tout mesurer). */
  sampled: boolean;
}

/**
 * Épaisseur locale : depuis le centre de chaque triangle, un rayon part vers l'intérieur (contre la
 * normale) et l'on retient la distance à la première autre face rencontrée. Coût : triangles mesurés
 * × triangles du maillage ; au-delà de `budget` tests, on ne mesure qu'un triangle sur k (version
 * allégée, signalée par `sampled`) pour ne jamais figer la page.
 */
export function thickness(pos: Float32Array, budget = 12_000_000): Thickness {
  const n = pos.length / 9;
  const values = new Float32Array(n).fill(Infinity);
  const step = Math.max(1, Math.ceil((n * n) / budget));
  for (let t = 0; t < n; t += step) {
    const o = t * 9;
    const ux = pos[o + 3] - pos[o], uy = pos[o + 4] - pos[o + 1], uz = pos[o + 5] - pos[o + 2];
    const wx = pos[o + 6] - pos[o], wy = pos[o + 7] - pos[o + 1], wz = pos[o + 8] - pos[o + 2];
    let dx = -(uy * wz - uz * wy), dy = -(uz * wx - ux * wz), dz = -(ux * wy - uy * wx);
    const len = Math.hypot(dx, dy, dz);
    if (!len) continue;
    dx /= len; dy /= len; dz /= len;
    const ox = (pos[o] + pos[o + 3] + pos[o + 6]) / 3;
    const oy = (pos[o + 1] + pos[o + 4] + pos[o + 7]) / 3;
    const oz = (pos[o + 2] + pos[o + 5] + pos[o + 8]) / 3;
    let best = Infinity;
    for (let s = 0; s < n; s++) {
      if (s === t) continue;
      // Möller–Trumbore : intersection du rayon avec le triangle s.
      const p = s * 9;
      const ax = pos[p], ay = pos[p + 1], az = pos[p + 2];
      const e1x = pos[p + 3] - ax, e1y = pos[p + 4] - ay, e1z = pos[p + 5] - az;
      const e2x = pos[p + 6] - ax, e2y = pos[p + 7] - ay, e2z = pos[p + 8] - az;
      const px = dy * e2z - dz * e2y, py = dz * e2x - dx * e2z, pz = dx * e2y - dy * e2x;
      const det = e1x * px + e1y * py + e1z * pz;
      if (Math.abs(det) < 1e-12) continue;
      const inv = 1 / det;
      const sx = ox - ax, sy = oy - ay, sz = oz - az;
      const u = (sx * px + sy * py + sz * pz) * inv;
      if (u < 0 || u > 1) continue;
      const qx = sy * e1z - sz * e1y, qy = sz * e1x - sx * e1z, qz = sx * e1y - sy * e1x;
      const v = (dx * qx + dy * qy + dz * qz) * inv;
      if (v < 0 || u + v > 1) continue;
      const d = (e2x * qx + e2y * qy + e2z * qz) * inv;
      if (d > 1e-6 && d < best) best = d;
    }
    values[t] = best;
  }
  return { values, sampled: step > 1 };
}

export type OrientationKind = 'cheap' | 'strong' | 'clean';
export interface OrientationChoice { kind: OrientationKind; down: Vec3 }

/**
 * Trois orientations à comparer, cherchées parmi les 26 directions de `autoOrient` :
 * - « cheap » : le moins de supports (celle de l'orientation automatique) ;
 * - « strong » : la pièce la moins haute, donc le plus de matière dans le plan des couches
 *   (une pièce FDM casse entre deux couches) ;
 * - « clean » : le moins de surface en surplomb, donc le moins de traces de supports.
 * Les doublons sont retirés : il peut n'en rester qu'une ou deux.
 */
export function orientationChoices(base: Float32Array, overhangDeg = 45): OrientationChoice[] {
  const n = base.length / 9;
  const sinT = Math.sin((overhangDeg * Math.PI) / 180);
  const dirs: Vec3[] = [];
  for (let a = -1; a <= 1; a++)
    for (let b = -1; b <= 1; b++)
      for (let c = -1; c <= 1; c++) {
        const l = Math.hypot(a, b, c);
        if (l) dirs.push([a / l, b / l, c / l]);
      }
  dirs.sort((p, q) => Math.abs(p[0]) + Math.abs(p[1]) + Math.abs(p[2]) - (Math.abs(q[0]) + Math.abs(q[1]) + Math.abs(q[2])));
  const stats = dirs.map((d) => {
    let lo = Infinity, hi = -Infinity, overhangArea = 0;
    for (let i = 0; i < base.length; i += 3) {
      const p = base[i] * d[0] + base[i + 1] * d[1] + base[i + 2] * d[2];
      if (p < lo) lo = p;
      if (p > hi) hi = p;
    }
    for (let t = 0; t < n; t++) {
      const o = t * 9;
      const ux = base[o + 3] - base[o], uy = base[o + 4] - base[o + 1], uz = base[o + 5] - base[o + 2];
      const wx = base[o + 6] - base[o], wy = base[o + 7] - base[o + 1], wz = base[o + 8] - base[o + 2];
      const nX = uy * wz - uz * wy, nY = uz * wx - ux * wz, nZ = ux * wy - uy * wx;
      const len = Math.hypot(nX, nY, nZ);
      if (!len || (nX * d[0] + nY * d[1] + nZ * d[2]) / len <= sinT) continue;
      // Face tournée vers le bas : en surplomb, sauf si elle repose sur le plateau.
      const h = hi - ((base[o] + base[o + 3] + base[o + 6]) * d[0] + (base[o + 1] + base[o + 4] + base[o + 7]) * d[1] + (base[o + 2] + base[o + 5] + base[o + 8]) * d[2]) / 3;
      if (h > MIN_H) overhangArea += len / 2;
    }
    return { d, height: hi - lo, overhangArea };
  });
  const pick = (score: (s: (typeof stats)[number]) => number): Vec3 =>
    stats.reduce((best, s) => (score(s) < score(best) - 1e-6 ? s : best)).d;
  const choices: OrientationChoice[] = [
    { kind: 'cheap', down: autoOrient(base, overhangDeg) },
    { kind: 'strong', down: pick((s) => s.height * 1e6 + s.overhangArea) },
    { kind: 'clean', down: pick((s) => s.overhangArea * 1e3 + s.height) },
  ];
  return choices.filter((c, i) => choices.findIndex((o) => o.down.every((v, k) => Math.abs(v - c.down[k]) < 1e-9)) === i);
}
