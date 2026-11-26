// Génère example/potence.stl et example/equerre.step : une petite potence (socle, montant, bras en porte-à-faux).
// Le bras est en surplomb : le fichier sert à essayer l'orientation et les supports.
//   node e2e/tools/make-example.mjs
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { ROOT } from '../support/python.mjs';

/** Les 12 triangles d'un pavé, normales vers l'extérieur. Dimensions en millimètres. */
function box([x0, y0, z0], [x1, y1, z1]) {
  const v = [
    [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
    [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
  ];
  const quads = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [2, 3, 7, 6], [1, 2, 6, 5], [3, 0, 4, 7]];
  return quads.flatMap(([a, b, c, d]) => [[v[a], v[b], v[c]], [v[a], v[c], v[d]]]);
}

const triangles = [
  ...box([0, 0, 0], [40, 30, 4]),      // socle
  ...box([4, 10, 4], [14, 20, 44]),    // montant
  ...box([4, 10, 44], [50, 20, 50]),   // bras : 36 mm de porte-à-faux
];

// STL binaire : en-tête de 80 octets, nombre de triangles, puis 50 octets par triangle.
const buffer = Buffer.alloc(84 + triangles.length * 50);
buffer.write('Atelier 3D - potence d exemple', 0, 'ascii');
buffer.writeUInt32LE(triangles.length, 80);
triangles.forEach(([a, b, c], i) => {
  const u = b.map((n, k) => n - a[k]);
  const w = c.map((n, k) => n - a[k]);
  const normal = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
  const length = Math.hypot(...normal) || 1;
  let offset = 84 + i * 50;
  for (const n of [...normal.map((k) => k / length), ...a, ...b, ...c]) {
    buffer.writeFloatLE(n, offset);
    offset += 4;
  }
});

const dir = path.join(ROOT, 'example');
mkdirSync(dir, { recursive: true });
const file = path.join(dir, 'potence.stl');
writeFileSync(file, buffer);
console.log(`${file} : ${triangles.length} triangles, ${buffer.length} octets`);

// ── Exemple STEP ────────────────────────────────────────────────────────────────────────
// Une équerre-potence : profil en C extrudé sur 20 mm, écrit comme un vrai solide B-rep
// (faces planes, arêtes, sommets) au format STEP AP214, sans bibliothèque de CAO.
function stepPrism(profile, depth, name) {
  const n = profile.length;
  const points = [...profile.map(([x, z]) => [x, 0, z]), ...profile.map(([x, z]) => [x, depth, z])];
  const faces = [
    profile.map((_, i) => i),                       // face avant (y = 0)
    profile.map((_, i) => n + i).reverse(),         // face arrière (y = depth)
    ...profile.map((_, i) => [i, n + i, n + ((i + 1) % n), (i + 1) % n]), // flancs
  ];

  const lines = [];
  const add = (text) => lines.push(text) && lines.length;        // renvoie le numéro #id
  const real = (v) => (Number.isInteger(v) ? `${v}.` : String(v));
  const triple = (v) => `(${v.map(real).join(',')})`;
  const sub = (a, b) => a.map((k, i) => k - b[i]);
  const unit = (v) => { const l = Math.hypot(...v); return v.map((k) => k / l); };
  const direction = (v) => add(`DIRECTION('',${triple(unit(v))})`);

  const cartesian = points.map((p) => add(`CARTESIAN_POINT('',${triple(p)})`));
  const vertex = cartesian.map((id) => add(`VERTEX_POINT('',#${id})`));

  const edges = new Map();
  const edge = (a, b) => {
    const key = a < b ? `${a}-${b}` : `${b}-${a}`;
    if (!edges.has(key)) {
      const [s, e] = a < b ? [a, b] : [b, a];
      const vector = add(`VECTOR('',#${direction(sub(points[e], points[s]))},1.)`);
      const line = add(`LINE('',#${cartesian[s]},#${vector})`);
      edges.set(key, add(`EDGE_CURVE('',#${vertex[s]},#${vertex[e]},#${line},.T.)`));
    }
    return add(`ORIENTED_EDGE('',*,*,#${edges.get(key)},${a < b ? '.T.' : '.F.'})`);
  };

  const faceIds = faces.map((f) => {
    const loop = add(`EDGE_LOOP('',(${f.map((v, i) => `#${edge(v, f[(i + 1) % f.length])}`).join(',')}))`);
    const bound = add(`FACE_OUTER_BOUND('',#${loop},.T.)`);
    const u = sub(points[f[1]], points[f[0]]);
    // Normale par la méthode de Newell : valable aussi pour un contour non convexe.
    const normal = f.reduce((acc, v, i) => {
      const [p, q] = [points[v], points[f[(i + 1) % f.length]]];
      return [acc[0] + (p[1] - q[1]) * (p[2] + q[2]), acc[1] + (p[2] - q[2]) * (p[0] + q[0]), acc[2] + (p[0] - q[0]) * (p[1] + q[1])];
    }, [0, 0, 0]);
    const axis = add(`AXIS2_PLACEMENT_3D('',#${cartesian[f[0]]},#${direction(normal)},#${direction(u)})`);
    const plane = add(`PLANE('',#${axis})`);
    return add(`ADVANCED_FACE('',(#${bound}),#${plane},.T.)`);
  });

  const shell = add(`CLOSED_SHELL('',(${faceIds.map((id) => `#${id}`).join(',')}))`);
  const solid = add(`MANIFOLD_SOLID_BREP('${name}',#${shell})`);
  const lengthUnit = add('(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))');
  const angleUnit = add('(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))');
  const solidAngle = add('(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())');
  const uncertainty = add(`UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-6),#${lengthUnit},'distance_accuracy_value','')`);
  const context = add(`(GEOMETRIC_REPRESENTATION_CONTEXT(3)GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#${uncertainty}))GLOBAL_UNIT_ASSIGNED_CONTEXT((#${lengthUnit},#${angleUnit},#${solidAngle}))REPRESENTATION_CONTEXT('',''))`);
  const origin = add(`CARTESIAN_POINT('',(0.,0.,0.))`);
  const placement = add(`AXIS2_PLACEMENT_3D('',#${origin},#${direction([0, 0, 1])},#${direction([1, 0, 0])})`);
  const representation = add(`ADVANCED_BREP_SHAPE_REPRESENTATION('',(#${placement},#${solid}),#${context})`);
  const appContext = add(`APPLICATION_CONTEXT('automotive design')`);
  add(`APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#${appContext})`);
  const productContext = add(`PRODUCT_CONTEXT('',#${appContext},'mechanical')`);
  const product = add(`PRODUCT('${name}','${name}','',(#${productContext}))`);
  add(`PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,(#${product}))`);
  const formation = add(`PRODUCT_DEFINITION_FORMATION('','',#${product})`);
  const definitionContext = add(`PRODUCT_DEFINITION_CONTEXT('part definition',#${appContext},'design')`);
  const definition = add(`PRODUCT_DEFINITION('design','',#${formation},#${definitionContext})`);
  const shape = add(`PRODUCT_DEFINITION_SHAPE('','',#${definition})`);
  add(`SHAPE_DEFINITION_REPRESENTATION(#${shape},#${representation})`);

  return [
    'ISO-10303-21;',
    'HEADER;',
    `FILE_DESCRIPTION(('${name}'),'2;1');`,
    `FILE_NAME('${name}.step','2026-01-01T00:00:00',(''),(''),'Atelier 3D','Atelier 3D','');`,
    `FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));`,
    'ENDSEC;',
    'DATA;',
    ...lines.map((text, i) => `#${i + 1}=${text};`),
    'ENDSEC;',
    'END-ISO-10303-21;',
    '',
  ].join('\n');
}

// Profil dans le plan XZ (sens trigonométrique) : socle, montant, bras de 40 mm en porte-à-faux.
const profile = [[0, 0], [40, 0], [40, 4], [10, 4], [10, 44], [50, 44], [50, 50], [0, 50]];
const stepPath = path.join(dir, 'equerre.step');
writeFileSync(stepPath, stepPrism(profile, 20, 'equerre'), 'ascii');
console.log(`${stepPath} : solide B-rep, ${profile.length + 2} faces`);

// Fichier d'essai des tests : un cube de 10 mm au format STEP, versionné dans e2e/support/.
const cubePath = path.join(ROOT, 'e2e', 'support', 'cube-10mm.step');
writeFileSync(cubePath, stepPrism([[0, 0], [10, 0], [10, 10], [0, 10]], 10, 'cube-10mm'), 'ascii');
console.log(`${cubePath} : cube de 10 mm pour les tests`);
