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
