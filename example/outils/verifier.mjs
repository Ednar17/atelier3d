// Relit les pièces avec les lecteurs three.js (STL, OBJ) ou en dézippant le 3MF, puis mesure :
//  - arêtes « ouvertes » au sens du site (geometry.ts openEdges : toute arête qui n'a pas exactement 2 faces) ;
//  - triangles d'aire nulle, coques (composantes connexes) ;
//  - volume compté par le site (somme des volumes signés, comme analyze) et volume réel de la matière
//    (union : nombre d'enroulement > 0, colonnes verticales de 0,2 mm).
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import { unzipSync, strFromU8 } from 'fflate';

const DIR = process.argv[2];
const noms = process.argv.slice(3);

function lire(nom) {
  const buf = readFileSync(path.join(DIR, nom));
  if (nom.endsWith('.stl')) return new STLLoader().parse(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.length)).attributes.position.array;
  if (nom.endsWith('.obj')) return new OBJLoader().parse(buf.toString('utf8')).children[0].geometry.attributes.position.array;
  const xml = strFromU8(unzipSync(new Uint8Array(buf))['3D/3dmodel.model']);
  const v = [...xml.matchAll(/<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"/g)].map((m) => [+m[1], +m[2], +m[3]]);
  const t = [...xml.matchAll(/<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"/g)];
  const pos = new Float32Array(t.length * 9);
  t.forEach((m, i) => [m[1], m[2], m[3]].forEach((k, j) => pos.set(v[+k], i * 9 + j * 3)));
  return pos;
}

function topologie(pos, eps = 1e-3) {
  const ids = new Map(); let next = 0;
  const id = (i) => { const k = `${Math.round(pos[i] / eps)},${Math.round(pos[i + 1] / eps)},${Math.round(pos[i + 2] / eps)}`; let r = ids.get(k); if (r === undefined) ids.set(k, (r = next++)); return r; };
  const aretes = new Map(); let plats = 0;
  const parent = [];
  const find = (x) => { while (parent[x] !== x) x = parent[x] = parent[parent[x]]; return x; };
  for (let t = 0; t < pos.length; t += 9) {
    const v = [id(t), id(t + 3), id(t + 6)];
    for (const x of v) if (parent[x] === undefined) parent[x] = x;
    if (v[0] === v[1] || v[1] === v[2] || v[0] === v[2]) { plats++; continue; }
    parent[find(v[0])] = find(v[1]); parent[find(v[1])] = find(v[2]);
    for (let e = 0; e < 3; e++) { const a = v[e], b = v[(e + 1) % 3]; const k = a < b ? a * 1e7 + b : b * 1e7 + a; aretes.set(k, (aretes.get(k) ?? 0) + 1); }
  }
  let horsDeux = 0; for (const n of aretes.values()) if (n !== 2) horsDeux++;
  const coques = new Set(parent.map((_, i) => find(i))).size;
  return { horsDeux, plats, coques };
}

function volumes(pos, cell = 0.2) {
  let signe = 0;
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (let i = 0; i < pos.length; i += 9) {
    const [ax, ay, az, bx, by, bz, cx, cy, cz] = pos.subarray(i, i + 9);
    signe += (ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx)) / 6;
    minX = Math.min(minX, ax, bx, cx); maxX = Math.max(maxX, ax, bx, cx); minY = Math.min(minY, ay, by, cy); maxY = Math.max(maxY, ay, by, cy);
  }
  const nx = Math.ceil((maxX - minX) / cell), ny = Math.ceil((maxY - minY) / cell);
  const cols = new Array(nx * ny);
  for (let i = 0; i < pos.length; i += 9) {
    const [ax, ay, az, bx, by, bz, cx, cy, cz] = pos.subarray(i, i + 9);
    const d = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay);                 // aire signée en XY ×2
    if (Math.abs(d) < 1e-12) continue;
    const i0 = Math.max(0, Math.ceil((Math.min(ax, bx, cx) - minX) / cell - 0.5)), i1 = Math.min(nx - 1, Math.floor((Math.max(ax, bx, cx) - minX) / cell - 0.5));
    const j0 = Math.max(0, Math.ceil((Math.min(ay, by, cy) - minY) / cell - 0.5)), j1 = Math.min(ny - 1, Math.floor((Math.max(ay, by, cy) - minY) / cell - 0.5));
    for (let j = j0; j <= j1; j++) for (let k = i0; k <= i1; k++) {
      const px = minX + (k + 0.5) * cell + 1e-7, py = minY + (j + 0.5) * cell + 3e-7;
      const s = ((bx - px) * (cy - py) - (cx - px) * (by - py)) / d, r = ((cx - px) * (ay - py) - (ax - px) * (cy - py)) / d;
      if (s < 0 || r < 0 || s + r > 1) continue;
      const z = s * az + r * bz + (1 - s - r) * cz;
      (cols[j * nx + k] ??= []).push(z, d > 0 ? -1 : 1);                       // face vers le haut : on sort (−1)
    }
  }
  let union = 0;
  for (const c of cols) {
    if (!c) continue;
    const o = Array.from({ length: c.length / 2 }, (_, q) => q).sort((a, b) => c[a * 2] - c[b * 2]);
    let w = 0, debut = 0;
    for (const q of o) {
      const z = c[q * 2], nw = w + c[q * 2 + 1];
      if (w <= 0 && nw > 0) debut = z;
      if (w > 0 && nw <= 0) union += z - debut;
      w = nw;
    }
  }
  return { signe: Math.abs(signe) / 1000, union: (union * cell * cell) / 1000 };
}

for (const nom of noms) {
  const pos = lire(nom);
  const t = topologie(pos), v = volumes(pos);
  const ecart = ((v.signe - v.union) / v.union) * 100;
  console.log(`${nom} : ${pos.length / 9} triangles, arêtes hors 2 faces ${t.horsDeux}, triangles plats ${t.plats}, coques ${t.coques}, ` +
    `volume compté par le site ${v.signe.toFixed(1)} cm³, volume réel (union) ${v.union.toFixed(1)} cm³, écart ${ecart >= 0 ? '+' : ''}${ecart.toFixed(1)} %`);
}
