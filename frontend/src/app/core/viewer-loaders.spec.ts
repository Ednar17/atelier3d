import * as THREE from 'three';
import * as fflateModule from 'three/examples/jsm/libs/fflate.module.js';
import { cubePositions, stlCube, wait } from '../testing';
import { ACCEPTED, MAX_FILE_BYTES, demoModel, loadModelFile } from './loaders';
import { MARK, Viewer } from './viewer';

const file = (content: BlobPart, name: string): File => new File([content], name);

// Les types fournis avec three.js ne décrivent pas cette bibliothèque de compression.
const { strToU8, zipSync } = fflateModule as unknown as { strToU8(text: string): Uint8Array; zipSync(files: Record<string, Uint8Array>): Uint8Array };

const objCube = (size: number): string => {
  const [a, b] = [-size / 2, size / 2];
  const v = [[a, a, 0], [b, a, 0], [b, b, 0], [a, b, 0], [a, a, size], [b, a, size], [b, b, size], [a, b, size]];
  const f = [[1, 4, 3, 2], [5, 6, 7, 8], [1, 2, 6, 5], [2, 3, 7, 6], [3, 4, 8, 7], [4, 1, 5, 8]];
  return [...v.map((p) => 'v ' + p.join(' ')), ...f.map((q) => 'f ' + q.join(' '))].join('\n');
};

/** Tétraèdre de 10 mm au format 3MF, placé à 100 mm de l'origine par la section « build ». */
const threeMf = (): Uint8Array => zipSync({
  '_rels/.rels': strToU8('<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'),
  '3D/3dmodel.model': strToU8('<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="fr-FR" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources><object id="1" type="model"><mesh><vertices><vertex x="0" y="0" z="0"/><vertex x="10" y="0" z="0"/><vertex x="0" y="10" z="0"/><vertex x="0" y="0" z="10"/></vertices><triangles><triangle v1="0" v2="2" v3="1"/><triangle v1="0" v2="1" v3="3"/><triangle v1="1" v2="2" v3="3"/><triangle v1="0" v2="3" v3="2"/></triangles></mesh></object></resources><build><item objectid="1" transform="1 0 0 0 1 0 0 0 1 100 0 0"/></build></model>'),
});

/** Remplace le web worker STEP : le test décide de ce qu'il répond. */
class FakeWorker {
  static created: FakeWorker[] = [];
  static reply: (worker: FakeWorker) => void = () => {};
  /** Dernier worker à avoir reçu un fichier (il peut avoir été créé par un test précédent). */
  static used: FakeWorker | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onerror: (() => void) | null = null;
  terminated = false;
  constructor(public url: string) { FakeWorker.created.push(this); }
  postMessage(): void { FakeWorker.used = this; FakeWorker.reply(this); }
  terminate(): void { this.terminated = true; }
}

describe('lecture des fichiers client', () => {
  const realWorker = window.Worker;

  beforeEach(() => {
    FakeWorker.created = [];
    FakeWorker.reply = () => {};
    (window as unknown as { Worker: unknown }).Worker = FakeWorker;
  });
  afterEach(() => { window.Worker = realWorker; });

  it('lit un STL binaire : 12 triangles pour un cube', async () => {
    const positions = await loadModelFile(file(stlCube(20), 'Cube.STL'));
    expect(positions.length).toBe(12 * 9);
    expect(Math.max(...positions)).toBe(20);
  });

  it('lit un OBJ et découpe ses faces à quatre côtés en triangles', async () => {
    const positions = await loadModelFile(file(objCube(20), 'cube.OBJ'));
    expect(positions.length).toBe(12 * 9);
    expect(Math.max(...positions)).toBe(20);
  });

  it('refuse un OBJ qui ne contient que des points ou des lignes', async () => {
    await expectAsync(loadModelFile(file('v 0 0 0\nv 1 0 0\nv 0 1 0\nl 1 2 3', 'fil.obj'))).toBeRejectedWithError(/géométrie exploitable/);
  });

  it('lit un 3MF et applique la position de chaque pièce', async () => {
    const positions = await loadModelFile(file(threeMf().slice().buffer as ArrayBuffer, 'piece.3mf'));
    expect(positions.length).toBe(4 * 9);
    expect(Math.min(...positions.filter((_, i) => i % 3 === 0))).toBe(100);
    expect(Math.max(...positions)).toBe(110);
  });

  it('refuse un 3MF qui n’est pas une archive lisible', async () => {
    await expectAsync(loadModelFile(file('pas une archive', 'casse.3mf'))).toBeRejectedWithError('Ce fichier est illisible ou endommagé.');
  });

  it('refuse les formats inconnus sans lire le fichier', async () => {
    expect(ACCEPTED).toEqual(['stl', 'stp', 'step', '3mf', 'obj']);
    for (const name of ['virus.exe', 'photo.png', 'sans-extension', 'piege.stl.exe']) {
      await expectAsync(loadModelFile(file('x', name))).withContext(name).toBeRejectedWithError(/Format non pris en charge/);
    }
  });

  it('refuse un fichier de plus de 100 Mo', async () => {
    const huge = file('x', 'enorme.stl');
    Object.defineProperty(huge, 'size', { value: MAX_FILE_BYTES + 1 });
    await expectAsync(loadModelFile(huge)).toBeRejectedWithError(/trop volumineux/);
  });

  it('refuse un fichier sans géométrie ou aux coordonnées invalides', async () => {
    await expectAsync(loadModelFile(file('ceci n’est pas un modèle', 'faux.stl'))).toBeRejectedWithError(/géométrie exploitable|illisible/);
    const broken = new DataView(stlCube(10));
    broken.setFloat32(84 + 12, NaN, true);
    await expectAsync(loadModelFile(file(broken.buffer, 'nan.stl'))).toBeRejectedWithError(/géométrie exploitable/);
  });

  it('lit un STEP dans un web worker isolé, créé une seule fois', async () => {
    const triangle = new Float32Array([0, 0, 0, 10, 0, 0, 0, 10, 0]);
    FakeWorker.reply = (w) => setTimeout(() => w.onmessage?.({ data: { ok: true, positions: triangle } } as MessageEvent));
    FakeWorker.reply = (w) => setTimeout(() => w.onerror?.());            // repart d'un worker neuf
    await loadModelFile(file('x', 'purge.step')).catch(() => undefined);
    FakeWorker.created = [];
    FakeWorker.reply = (w) => setTimeout(() => w.onmessage?.({ data: { ok: true, positions: triangle } } as MessageEvent));
    expect(await loadModelFile(file('ISO-10303-21;', 'piece.step'))).toEqual(triangle);
    expect(await loadModelFile(file('ISO-10303-21;', 'piece.STP'))).toEqual(triangle);
    expect(FakeWorker.created.length).toBe(1);
    expect(FakeWorker.created[0].url).toBe('occt/step-worker.js');
  });

  it('donne un message unique quand le STEP est illisible', async () => {
    FakeWorker.reply = (w) => setTimeout(() => w.onmessage?.({ data: { ok: false } } as MessageEvent));
    await expectAsync(loadModelFile(file('n’importe quoi', 'casse.step'))).toBeRejectedWithError('Ce fichier est illisible ou endommagé.');
  });

  it('jette le worker s’il plante, et en recrée un pour le fichier suivant', async () => {
    FakeWorker.reply = (w) => setTimeout(() => w.onerror?.());
    await expectAsync(loadModelFile(file('x', 'plante.step'))).toBeRejectedWithError('Ce fichier est illisible ou endommagé.');
    const crashed = FakeWorker.used!;
    expect(crashed.terminated).toBeTrue();
    FakeWorker.reply = (w) => setTimeout(() => w.onmessage?.({ data: { ok: true, positions: new Float32Array(9).fill(1) } } as MessageEvent));
    await loadModelFile(file('x', 'suivant.step'));
    expect(FakeWorker.used).not.toBe(crashed);
    expect(FakeWorker.used!.terminated).toBeFalse();
  });

  it('abandonne un STEP qui ne répond pas au bout de deux minutes', async () => {
    // Seul le minuteur de deux minutes est intercepté. Une horloge simulée globale (jasmine.clock)
    // fausserait aussi les minuteurs réels encore en vie, qui ne pourraient plus être arrêtés.
    const realSetTimeout = window.setTimeout.bind(window);
    let expire: (() => void) | undefined;
    spyOn(window, 'setTimeout').and.callFake(((handler: () => void, ms?: number) =>
      ms === 120_000 ? (expire = handler, 0) : realSetTimeout(handler, ms)) as unknown as typeof window.setTimeout);
    const outcome = loadModelFile(file('x', 'bloque.step')).then(() => 'lu', (e: Error) => e.message);
    for (let i = 0; i < 400 && !expire; i++) await new Promise((resolve) => realSetTimeout(resolve, 5));
    expire!();
    expect(await outcome).toBe('Ce fichier est illisible ou endommagé.');
  });

  it('fournit une pièce d’exemple exploitable', () => {
    const demo = demoModel();
    expect(demo.length % 9).toBe(0);
    expect(demo.length).toBeGreaterThan(9 * 12);
    expect(demo.every(Number.isFinite)).toBeTrue();
  });
});

const LOOK = { color: '#336699', roughness: 0.6, metalness: 0 };

describe('visionneuse 3D', () => {
  let host: HTMLDivElement;
  let viewer: Viewer;

  beforeEach(() => {
    host = document.createElement('div');
    host.style.cssText = 'position:fixed;left:0;top:0;width:320px;height:240px';
    document.body.appendChild(host);
    viewer = new Viewer(host, [256, 256, 256]);
    // Les événements de pointeur fabriqués par un test n'ont pas de pointeur réel à capturer.
    const canvas = host.querySelector('canvas')!;
    canvas.setPointerCapture = () => {};
    canvas.releasePointerCapture = () => {};
  });

  afterEach(() => {
    viewer.dispose();
    host.remove();
  });

  const internals = () => viewer as unknown as {
    mesh: THREE.Mesh | null; supports: THREE.InstancedMesh | null; scene: THREE.Scene; camera: THREE.PerspectiveCamera;
    resize(): void; renderer: THREE.WebGLRenderer; bedBox: THREE.LineSegments; bedGroup: THREE.Group;
    clip: THREE.Plane; measure: THREE.Group; material: THREE.MeshStandardMaterial;
  };

  function click(from: [number, number], to: [number, number] = from): void {
    const canvas = host.querySelector('canvas')!;
    canvas.dispatchEvent(new PointerEvent('pointerdown', { clientX: from[0], clientY: from[1], bubbles: true }));
    canvas.dispatchEvent(new PointerEvent('pointerup', { clientX: to[0], clientY: to[1], bubbles: true }));
  }

  it('installe un canevas à la taille du conteneur', () => {
    const canvas = host.querySelector('canvas')!;
    expect(canvas).toBeTruthy();
    expect(internals().camera.aspect).toBeCloseTo(320 / 240, 3);
  });

  it('colore les surplombs et remplace l’ancien maillage sans fuite', () => {
    const positions = cubePositions(40);
    const flags = new Uint8Array(12);
    flags[0] = 1;
    viewer.setModel(positions, flags, LOOK);
    const first = internals().mesh!;
    const colors = first.geometry.getAttribute('color').array as Float32Array;
    expect([colors[0], colors[1], colors[2]]).not.toEqual([colors[9 * 2], colors[9 * 2 + 1], colors[9 * 2 + 2]]);   // triangle 0 en rouge
    const disposed = spyOn(first.geometry, 'dispose').and.callThrough();

    viewer.setModel(positions, new Uint8Array(12), LOOK);                // aucune marque
    expect(disposed).toHaveBeenCalled();
    const flat = internals().mesh!.geometry.getAttribute('color').array as Float32Array;
    expect([flat[0], flat[1], flat[2]]).toEqual([flat[18], flat[19], flat[20]]);
    expect(internals().scene.children.filter((c) => (c as THREE.Mesh).isMesh && c === first).length).toBe(0);
  });

  it('peint chaque marque de sa couleur et applique l’aspect de la matière', () => {
    const marks = new Uint8Array(12);
    marks[0] = MARK.overhang; marks[2] = MARK.outside; marks[4] = MARK.thin;
    viewer.setModel(cubePositions(40), marks, { color: '#ffffff', roughness: 0.2, metalness: 0.3 });
    const colors = internals().mesh!.geometry.getAttribute('color').array as Float32Array;
    const rgb = (t: number) => [colors[t * 9], colors[t * 9 + 1], colors[t * 9 + 2]].map((v) => Math.round(v * 100));
    expect(new Set([rgb(0), rgb(2), rgb(4), rgb(6)].map(String)).size).toBe(4);       // quatre couleurs distinctes
    expect(rgb(6)).toEqual([100, 100, 100]);                                              // sans marque : la couleur du filament
    expect([internals().material.roughness, internals().material.metalness]).toEqual([0.2, 0.3]);
  });

  it('suit le volume réel de la machine et le cadre rougit quand la pièce dépasse', () => {
    const before = internals().bedBox;
    viewer.setBed([256, 256, 256]);
    expect(internals().bedBox).withContext('même volume : rien à refaire').toBe(before);
    viewer.setBed([180, 180, 180]);
    const box = internals().bedBox;
    expect(box).not.toBe(before);
    expect(new THREE.Box3().setFromObject(box).max.z).toBeCloseTo(180, 3);
    expect(internals().bedGroup.children.length).toBe(3);                                 // grille, plateau, cadre
    viewer.setBedAlert(true);
    expect((box.material as THREE.LineBasicMaterial).color.getHexString()).toBe('e5132e');
    viewer.setBedAlert(false);
    expect((box.material as THREE.LineBasicMaterial).color.getHexString()).toBe('3d4654');
  });

  it('aperçu des couches : coupe la pièce et les supports à la hauteur choisie', () => {
    viewer.setClip(12.5);
    expect(internals().clip.constant).toBe(12.5);
    expect(internals().material.clippingPlanes).toContain(internals().clip);
    viewer.setClip(null);
    expect(internals().clip.constant).toBe(Infinity);
  });

  it('mesure : affiche les points et le segment qui les relie', () => {
    viewer.setMeasure([new THREE.Vector3(0, 0, 0)]);
    expect(internals().measure.children.length).toBe(1);
    viewer.setMeasure([new THREE.Vector3(0, 0, 0), new THREE.Vector3(10, 0, 0)]);
    expect(internals().measure.children.length).toBe(3);                                 // deux points, un segment
    viewer.setMeasure([]);
    expect(internals().measure.children.length).toBe(0);
  });

  it('mode mesure : un clic sur la pièce renvoie le point touché', () => {
    viewer.setModel(cubePositions(60), new Uint8Array(12), LOOK);
    viewer.fit([60, 60, 60]);
    const points: THREE.Vector3[] = [];
    const faces = jasmine.createSpy('face');
    viewer.onPointPick = (p) => points.push(p);
    viewer.onFacePick = faces;
    viewer.measureMode = true;
    click([160, 120]);
    expect(points.length).toBe(1);
    expect(faces).not.toHaveBeenCalled();
    viewer.onPointPick = null;
    click([160, 120]);                                                                    // sans écouteur : rien
    expect(points.length).toBe(1);
  });

  it('dessine les colonnes de support en une seule passe, puis les retire', () => {
    viewer.setSupports([0, 0, 0, 10, 4, 0, 2, 20], 2);
    const supports = internals().supports!;
    expect(supports.count).toBe(2);
    const matrix = new THREE.Matrix4();
    supports.getMatrixAt(1, matrix);
    const position = new THREE.Vector3().setFromMatrixPosition(matrix);
    expect([position.x, position.y, position.z]).toEqual([4, 0, 11]);     // centrée entre 2 et 20
    viewer.setSupports(null, 2);
    expect(internals().supports).toBeNull();
    viewer.setSupports([], 2);
    expect(internals().supports).toBeNull();
  });

  it('cadre la caméra sur la pièce', () => {
    viewer.fit([40, 40, 40]);
    const near = internals().camera.position.length();
    viewer.fit([200, 200, 200]);
    expect(internals().camera.position.length()).toBeGreaterThan(near);
  });

  it('« poser une face » : un clic sur la pièce renvoie la normale de la face, pas un glisser', () => {
    viewer.setModel(cubePositions(60), new Uint8Array(12), LOOK);
    viewer.fit([60, 60, 60]);
    const picked: THREE.Vector3[] = [];
    viewer.onFacePick = (normal) => picked.push(normal);

    click([160, 120]);
    expect(picked.length).withContext('mode désactivé').toBe(0);

    viewer.pickMode = true;
    click([160, 120], [200, 160]);
    expect(picked.length).withContext('glisser').toBe(0);
    click([2, 2]);
    expect(picked.length).withContext('clic dans le vide').toBe(0);
    click([160, 120]);
    expect(picked.length).toBe(1);
    expect(picked[0].length()).toBeCloseTo(1, 5);

    host.querySelector('canvas')!.dispatchEvent(new PointerEvent('pointerup', { clientX: 160, clientY: 120 }));
    expect(picked.length).toBe(2);                    // le dernier point d'appui reste valable
  });

  it('ignore un clic tant qu’aucune pièce n’est chargée', () => {
    viewer.pickMode = true;
    const spy = jasmine.createSpy('pick');
    viewer.onFacePick = spy;
    host.querySelector('canvas')!.dispatchEvent(new PointerEvent('pointerup', { clientX: 1, clientY: 1 }));   // relâché sans appui
    click([160, 120]);
    expect(spy).not.toHaveBeenCalled();
  });

  it('ne redessine pas dans un conteneur masqué et suit les redimensionnements', async () => {
    const draw = spyOn(internals().renderer, 'render').and.callThrough();
    host.style.display = 'none';
    internals().resize();
    expect(draw).not.toHaveBeenCalled();
    host.style.display = '';
    host.style.width = '400px';
    await wait(500);                                  // ResizeObserver
    expect(draw).toHaveBeenCalled();
    draw.calls.reset();
    viewer.fit([20, 20, 20]);                         // rendu demandé pour la prochaine image…
    internals().resize();                             // …mais setSize efface le canevas : dessin immédiat, sans clignotement
    expect(draw).toHaveBeenCalledTimes(1);
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    expect(draw).withContext('le rendu en attente est devenu inutile').toHaveBeenCalledTimes(1);
    expect(internals().camera.aspect).toBeCloseTo(400 / 240, 2);
  });

  it('redessine quand la caméra bouge, sans boucle permanente', async () => {
    await wait(500);                                  // laisse passer le premier dimensionnement
    const render = spyOn(viewer, 'render').and.callThrough();
    await wait(150);
    expect(render).not.toHaveBeenCalled();            // rien ne change : aucun rendu
    viewer.fit([10, 10, 10]);
    expect(render).toHaveBeenCalled();
  });

  it('dessine une seule fois par image, même après plusieurs changements à la suite', async () => {
    await wait(100);                                  // laisse passer le premier dimensionnement
    const draw = spyOn(internals().renderer, 'render').and.callThrough();
    viewer.setModel(cubePositions(40), new Uint8Array(12), LOOK);
    viewer.setBedAlert(true);
    viewer.setMeasure([]);
    viewer.setSupports([0, 0, 0, 10], 2);
    viewer.fit([40, 40, 40]);
    expect(draw).withContext('rien de dessiné pendant les changements').not.toHaveBeenCalled();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    expect(draw).toHaveBeenCalledTimes(1);
  });

  it('n’essaie plus de dessiner une fois détruite', async () => {
    const other = document.createElement('div');
    other.style.cssText = 'width:100px;height:100px';
    document.body.appendChild(other);
    const second = new Viewer(other, [100, 100, 100]);
    const draw = spyOn((second as unknown as { renderer: THREE.WebGLRenderer }).renderer, 'render');
    second.fit([10, 10, 10]);                         // rendu demandé…
    second.dispose();                                 // …puis visionneuse détruite avant l'image suivante
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    expect(draw).not.toHaveBeenCalled();
    other.remove();
  });

  it('libère le canevas et la mémoire graphique à la destruction', () => {
    viewer.setModel(cubePositions(10), new Uint8Array(12), LOOK);
    viewer.setSupports([0, 0, 0, 5], 2);
    const other = document.createElement('div');
    other.style.cssText = 'width:100px;height:100px';
    document.body.appendChild(other);
    const second = new Viewer(other, [100, 100, 100]);
    second.dispose();
    expect(other.querySelector('canvas')).toBeNull();
    other.remove();
  });
});
