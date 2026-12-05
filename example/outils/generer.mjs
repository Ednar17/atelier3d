// Cinq pièces d'exemple très complexes pour Atelier 3D (dimensions en mm, plateau 256³).
// Usage : node generer.mjs <dossier de sortie>
import * as THREE from 'three';
import { mergeGeometries, mergeVertices } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { zipSync, strToU8 } from 'fflate';
import { writeFileSync, mkdirSync } from 'node:fs';
import path from 'node:path';

const OUT = process.argv[2];
mkdirSync(OUT, { recursive: true });

const flat = (g) => (g.index ? g.toNonIndexed() : g);
const clean = (g) => { const n = flat(g); for (const k of Object.keys(n.attributes)) if (k !== 'position') n.deleteAttribute(k); return n; };
const merge = (list) => mergeGeometries(list.map(clean));
/** Retire les triangles d'aire nulle (ExtrudeGeometry en produit le long des trous). */
function sansPlats(g) {
  const p = flat(g).attributes.position.array, out = [];
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3();
  for (let i = 0; i < p.length; i += 9) {
    a.fromArray(p, i); b.fromArray(p, i + 3); c.fromArray(p, i + 6);
    if (b.clone().sub(a).cross(c.clone().sub(a)).length() > 1e-9) for (let k = 0; k < 9; k++) out.push(p[i + k]);
  }
  const r = new THREE.BufferGeometry();
  r.setAttribute('position', new THREE.Float32BufferAttribute(out, 3));
  return r;
}

/**
 * Surface fermée d'un champ scalaire (intérieur : f < 0) par tétraèdres marchants : sans ambiguïté,
 * chaque arête est partagée par exactement deux triangles. Le champ doit être positif au bord de la grille.
 */
function tetraedresMarchants(f, min, max, pas) {
  const n = [0, 1, 2].map((k) => Math.round((max[k] - min[k]) / pas));
  const [nx, ny, nz] = n, sx = nx + 1, sy = ny + 1;
  const val = new Float32Array(sx * sy * (nz + 1));
  for (let k = 0; k <= nz; k++) for (let j = 0; j <= ny; j++) for (let i = 0; i <= nx; i++) {
    let v = f(min[0] + i * pas, min[1] + j * pas, min[2] + k * pas);
    // Aucun point de grille trop près de la surface : sinon plusieurs sommets s'y confondent
    // (triangles écrasés après soudure).
    if (Math.abs(v) < pas * 0.03) v = v < 0 ? -pas * 0.03 : pas * 0.03;
    val[i + sx * (j + sy * k)] = v;
  }
  const P = (id) => { const i = id % sx, j = Math.floor(id / sx) % sy, k = Math.floor(id / (sx * sy)); return [min[0] + i * pas, min[1] + j * pas, min[2] + k * pas]; };
  const cache = new Map();
  const sommet = (a, b) => {                                 // point d'annulation sur l'arête a-b (calcul identique des deux côtés)
    if (a > b) [a, b] = [b, a];
    const key = a * 4294967296 + b;
    let v = cache.get(key);
    if (!v) { const pa = P(a), pb = P(b), t = val[a] / (val[a] - val[b]); v = pa.map((x, k) => x + t * (pb[k] - x)); cache.set(key, v); }
    return v;
  };
  const pos = [];
  const tri = (a, b, c, dedans) => {                         // oriente la face vers l'extérieur (f croissant)
    const u = b.map((x, k) => x - a[k]), w = c.map((x, k) => x - a[k]);
    const nrm = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
    const g = [0, 1, 2].map((k) => dedans[k]);
    if (nrm[0] * g[0] + nrm[1] * g[1] + nrm[2] * g[2] < 0) pos.push(...a, ...b, ...c); else pos.push(...a, ...c, ...b);
  };
  // Cube découpé en 6 tétraèdres autour de la diagonale 0-6 (découpage identique partout : surface étanche).
  const TETS = [[0, 5, 1, 6], [0, 1, 2, 6], [0, 2, 3, 6], [0, 3, 7, 6], [0, 7, 4, 6], [0, 4, 5, 6]];
  const OFF = [[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]];
  for (let k = 0; k < nz; k++) for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const c = OFF.map(([a, b, d]) => (i + a) + sx * ((j + b) + sy * (k + d)));
    let neg = 0, pos8 = 0;
    for (const id of c) val[id] < 0 ? neg++ : pos8++;
    if (!neg || !pos8) continue;
    for (const t of TETS) {
      const v = t.map((q) => c[q]);
      const ins = v.filter((id) => val[id] < 0), out = v.filter((id) => val[id] >= 0);
      if (!ins.length || !out.length) continue;
      // direction « vers l'intérieur » : du barycentre des sommets extérieurs vers celui des intérieurs
      const bary = (l) => [0, 1, 2].map((q) => l.reduce((s, id) => s + P(id)[q], 0) / l.length);
      const bi = bary(ins), bo = bary(out), dedans = bi.map((x, q) => x - bo[q]);
      if (ins.length === 1 || out.length === 1) {
        const [seul, autres] = ins.length === 1 ? [ins[0], out] : [out[0], ins];
        tri(sommet(seul, autres[0]), sommet(seul, autres[1]), sommet(seul, autres[2]), dedans);
      } else {
        const [a, b] = ins, [c2, d] = out;
        const p1 = sommet(a, c2), p2 = sommet(a, d), p3 = sommet(b, d), p4 = sommet(b, c2);
        tri(p1, p2, p3, dedans); tri(p1, p3, p4, dedans);
      }
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  return g;
}

/** Pose la pièce sur le plateau (z min = 0), centrée en XY. */
function poser(g) {
  g.computeBoundingBox();
  const b = g.boundingBox;
  g.translate(-(b.min.x + b.max.x) / 2, -(b.min.y + b.max.y) / 2, -b.min.z);
  return g;
}

function stlBinaire(g, titre) {
  const p = flat(g).attributes.position.array;
  const n = p.length / 9;
  const buf = Buffer.alloc(84 + n * 50);
  buf.write(titre.slice(0, 79), 0, 'ascii');
  buf.writeUInt32LE(n, 80);
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), nn = new THREE.Vector3();
  for (let t = 0; t < n; t++) {
    a.fromArray(p, t * 9); b.fromArray(p, t * 9 + 3); c.fromArray(p, t * 9 + 6);
    nn.subVectors(c, b).cross(b.clone().sub(a)).normalize().negate();
    const o = 84 + t * 50;
    [nn, a, b, c].forEach((v, k) => { buf.writeFloatLE(v.x || 0, o + k * 12); buf.writeFloatLE(v.y || 0, o + k * 12 + 4); buf.writeFloatLE(v.z || 0, o + k * 12 + 8); });
  }
  return buf;
}

function obj(g, titre) {
  const w = mergeVertices(clean(g), 1e-4);
  const p = w.attributes.position.array, idx = w.index.array;
  const lignes = [`# ${titre}`, '# Atelier 3D - piece d exemple, unites : mm', 'o piece'];
  for (let i = 0; i < p.length; i += 3) lignes.push(`v ${p[i].toFixed(4)} ${p[i + 1].toFixed(4)} ${p[i + 2].toFixed(4)}`);
  for (let i = 0; i < idx.length; i += 3) lignes.push(`f ${idx[i] + 1} ${idx[i + 1] + 1} ${idx[i + 2] + 1}`);
  return lignes.join('\n') + '\n';
}

function troisMF(g, titre) {
  const w = mergeVertices(clean(g), 1e-4);
  const p = w.attributes.position.array, idx = w.index.array;
  const v = [], t = [];
  for (let i = 0; i < p.length; i += 3) v.push(`<vertex x="${p[i].toFixed(4)}" y="${p[i + 1].toFixed(4)}" z="${p[i + 2].toFixed(4)}"/>`);
  for (let i = 0; i < idx.length; i += 3) t.push(`<triangle v1="${idx[i]}" v2="${idx[i + 1]}" v3="${idx[i + 2]}"/>`);
  const model = `<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="fr-FR" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">
<metadata name="Title">${titre}</metadata>
<resources><object id="1" type="model"><mesh><vertices>${v.join('')}</vertices><triangles>${t.join('')}</triangles></mesh></object></resources>
<build><item objectid="1"/></build>
</model>`;
  return zipSync({
    '[Content_Types].xml': strToU8('<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>'),
    '_rels/.rels': strToU8('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'),
    '3D/3dmodel.model': strToU8(model),
  }, { level: 9 });
}

/** Cylindre plein entre deux points. */
function barre(a, b, r0, r1 = r0, seg = 12) {
  const dir = new THREE.Vector3().subVectors(b, a);
  const g = new THREE.CylinderGeometry(r1, r0, dir.length(), seg, 1, false);
  g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize()));
  g.translate((a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2);
  return g;
}
const boule = (p, r, w = 14, h = 10) => new THREE.SphereGeometry(r, w, h).translate(p.x, p.y, p.z);

// ── 1. Nœud torique (3,7) : tube entrelacé, surplombs partout ──
function noeud() {
  return poser(new THREE.TorusKnotGeometry(62, 13, 1800, 96, 3, 7));
}

// ── 2. Tour d'engrenages torsadée, percée de 7 trous, sur 140 mm ──
function tour() {
  const dents = 36, rExt = 48, rInt = 42;
  const s = new THREE.Shape();
  for (let i = 0; i <= dents * 4; i++) {
    const ang = (i / (dents * 4)) * Math.PI * 2;
    const r = [rInt, rExt, rExt, rInt][i % 4];
    const x = r * Math.cos(ang), y = r * Math.sin(ang);
    i ? s.lineTo(x, y) : s.moveTo(x, y);
  }
  const trou = (cx, cy, r) => { const h = new THREE.Path(); h.absarc(cx, cy, r, 0, Math.PI * 2, true); return h; };
  s.holes.push(trou(0, 0, 12));
  for (let k = 0; k < 6; k++) s.holes.push(trou(27 * Math.cos(k * Math.PI / 3), 27 * Math.sin(k * Math.PI / 3), 6));
  const g = clean(new THREE.ExtrudeGeometry(s, { depth: 140, steps: 280, bevelEnabled: false, curveSegments: 48 }));
  const p = g.attributes.position;
  for (let i = 0; i < p.count; i++) {
    const z = p.getZ(i), a = (z / 140) * Math.PI * 1.25;          // 225° de torsion
    const k = 1 - 0.25 * Math.sin((z / 140) * Math.PI);            // taille de guêpe au milieu
    const x = p.getX(i) * k, y = p.getY(i) * k;
    p.setXY(i, x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a));
  }
  return poser(sansPlats(g));
}

// ── 3. Treillis gyroïde : une seule paroi de ~2 mm, fermée, dans un cube de 100 mm (3 périodes) ──
function gyroide() {
  const L = 100 / 3, h = 50, w = (2 * Math.PI) / L;
  const f = (x, y, z) => {
    const g = Math.sin(w * x) * Math.cos(w * y) + Math.sin(w * y) * Math.cos(w * z) + Math.sin(w * z) * Math.cos(w * x);
    const paroi = (Math.abs(g) - 0.4) / (w * 1.2);           // ≈ distance en mm à la paroi (≈ 2,5 mm d'épaisseur)
    const boite = Math.max(Math.abs(x), Math.abs(y), Math.abs(z)) - h;
    return Math.max(paroi, boite);
  };
  return poser(tetraedresMarchants(f, [-h - 3.2, -h - 3.2, -h - 3.2], [h + 3.2, h + 3.2, h + 3.2], 1.6));
}

// ── (ancien) Treillis cubique 8×8×8 : barres qui se croisent, gardé hors liste ──
function treillis() {
  const n = 8, pas = 14, r = 1.3, parts = [];
  for (let i = 0; i <= n; i++) for (let j = 0; j <= n; j++) for (let k = 0; k <= n; k++) {
    const p = new THREE.Vector3(i * pas, j * pas, k * pas);
    parts.push(boule(p, r * 1.6));
    if (i < n) parts.push(barre(p, new THREE.Vector3((i + 1) * pas, j * pas, k * pas), r));
    if (j < n) parts.push(barre(p, new THREE.Vector3(i * pas, (j + 1) * pas, k * pas), r));
    if (k < n) parts.push(barre(p, new THREE.Vector3(i * pas, j * pas, (k + 1) * pas), r));
    if (i < n && j < n && k < n && (i + j + k) % 2 === 0)        // diagonales alternées : contreventement
      parts.push(barre(p, new THREE.Vector3((i + 1) * pas, (j + 1) * pas, (k + 1) * pas), r * 0.8, r * 0.8, 8));
  }
  return poser(merge(parts));
}

// ── 4. Vase spirale à parois fines (0,6 mm), ondulé, 180 mm ──
function vase() {
  const H = 180, fond = 2, ep = 0.6, NA = 320, NZ = 220;
  const R = (t, z) => 38 + 14 * Math.sin((z / H) * Math.PI * 1.2) + 4.5 * Math.sin(7 * t + z / 14) + 2 * Math.cos(13 * t - z / 9);
  const pos = [];
  const tri = (a, b, c) => pos.push(...a, ...b, ...c);
  const pt = (t, z, dr = 0) => { const r = R(t, z) - dr; return [r * Math.cos(t), r * Math.sin(t), z]; };
  const T = (i) => (i % NA) / NA * Math.PI * 2;
  for (let j = 0; j < NZ; j++) {
    const z0 = (j / NZ) * H, z1 = ((j + 1) / NZ) * H;
    const zi0 = fond + (j / NZ) * (H - fond), zi1 = fond + ((j + 1) / NZ) * (H - fond);
    for (let i = 0; i < NA; i++) {
      const a = T(i), b = T(i + 1);
      tri(pt(a, z0), pt(b, z0), pt(b, z1)); tri(pt(a, z0), pt(b, z1), pt(a, z1));                       // extérieur
      tri(pt(a, zi0, ep), pt(b, zi1, ep), pt(b, zi0, ep)); tri(pt(a, zi0, ep), pt(a, zi1, ep), pt(b, zi1, ep)); // intérieur
    }
  }
  for (let i = 0; i < NA; i++) {
    const a = T(i), b = T(i + 1);
    tri([0, 0, 0], pt(b, 0), pt(a, 0));                       // dessous
    tri([0, 0, fond], pt(a, fond, ep), pt(b, fond, ep));      // fond intérieur
    tri(pt(a, H), pt(b, H), pt(b, H, ep)); tri(pt(a, H), pt(b, H, ep), pt(a, H, ep));   // lèvre
  }
  // Raccord entre le bas de la paroi extérieure (z=0) et le dessous : déjà commun. Raccord intérieur :
  // la paroi intérieure démarre à z=fond, au bord du fond intérieur.
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  return poser(g);
}

// ── 5. Arbre fractal : 8 niveaux, 255 branches en porte-à-faux, sur un socle ──
function arbre() {
  const parts = [new THREE.CylinderGeometry(45, 50, 6, 64).rotateX(Math.PI / 2).translate(0, 0, 3)];
  let alea = 7;
  const rnd = () => ((alea = (alea * 16807) % 2147483647) / 2147483647);
  function pousse(base, dir, long, r, niveau) {
    const bout = base.clone().addScaledVector(dir, long);
    parts.push(barre(base, bout, r, r * 0.72, 16), boule(bout, r * 0.72, 16, 12));
    if (niveau === 0) return;
    const axe = new THREE.Vector3(rnd() - 0.5, rnd() - 0.5, 0).normalize();
    for (const s of [-1, 1]) {
      const d = dir.clone().applyAxisAngle(axe, s * (0.45 + rnd() * 0.25)).applyAxisAngle(new THREE.Vector3(0, 0, 1), rnd() * 1.2);
      pousse(bout, d.normalize(), long * 0.76, r * 0.72, niveau - 1);
    }
  }
  pousse(new THREE.Vector3(0, 0, 5), new THREE.Vector3(0, 0, 1), 52, 7, 7);
  return poser(merge(parts));
}

const pieces = [
  ['noeud-torique-3-7.stl', 'Noeud torique (3,7)', noeud, stlBinaire],
  ['tour-engrenages-torsadee.obj', 'Tour d engrenages torsadee, 36 dents, 7 trous', tour, obj],
  ['treillis-gyroide.stl', 'Treillis gyroide, paroi unique fermee', gyroide, stlBinaire],
  ['vase-spirale-parois-fines.3mf', 'Vase spirale, parois de 0,6 mm', vase, troisMF],
  ['arbre-fractal.stl', 'Arbre fractal, 255 branches', arbre, stlBinaire],
];
for (const [nom, titre, fabrique, format] of pieces) {
  const g = fabrique();
  g.computeBoundingBox();
  const s = new THREE.Vector3(); g.boundingBox.getSize(s);
  const data = format(g, titre);
  writeFileSync(path.join(OUT, nom), data);
  const n = (g.index ? g.index.count : g.attributes.position.count) / 3;
  console.log(`${nom} : ${Math.round(n).toLocaleString('fr-FR')} triangles, ${s.x.toFixed(1)} × ${s.y.toFixed(1)} × ${s.z.toFixed(1)} mm, ${(data.length / 1048576).toFixed(1)} Mo`);
}
