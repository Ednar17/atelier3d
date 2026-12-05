import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { Vec3 } from './geometry';

/** Couleurs des marques par triangle : 1 surplomb, 2 hors du volume d'impression, 3 paroi trop fine. */
export const MARK = { overhang: 1, outside: 2, thin: 3 } as const;
const MARK_COLORS = [null, new THREE.Color('#ff4d2e'), new THREE.Color('#e5132e'), new THREE.Color('#b44dff')];
const BOX = 0x3d4654, BOX_ALERT = 0xe5132e;

/** Aspect du filament : couleur et brillance (une pièce en PETG brille, une en PLA reste satinée). */
export interface Look { color: string; roughness: number; metalness: number }

/** Visionneuse 3D : plateau, pièce, surplombs colorés et colonnes de support. */
export class Viewer {
  onFacePick: ((normal: THREE.Vector3) => void) | null = null;
  /** Mode mesure : chaque clic sur la pièce renvoie le point touché (mm). */
  onPointPick: ((point: THREE.Vector3) => void) | null = null;
  pickMode = false;
  measureMode = false;

  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera = new THREE.PerspectiveCamera(40, 1, 1, 5000);
  private controls: OrbitControls;
  private mesh: THREE.Mesh | null = null;
  private supports: THREE.InstancedMesh | null = null;
  private material = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.65, metalness: 0.05, side: THREE.DoubleSide });
  private supportGeo = new THREE.BoxGeometry(1, 1, 1);
  private supportMat = new THREE.MeshStandardMaterial({ color: 0x35c2b0, transparent: true, opacity: 0.75, roughness: 0.8 });
  private observer: ResizeObserver;
  private bedGroup = new THREE.Group();
  private bedBox: THREE.LineSegments | null = null;
  private clip = new THREE.Plane(new THREE.Vector3(0, 0, -1), Infinity);
  private measure = new THREE.Group();
  private measureMat = new THREE.LineBasicMaterial({ color: 0xffd23f, depthTest: false });
  private markerGeo = new THREE.SphereGeometry(1, 12, 8);
  private markerMat = new THREE.MeshBasicMaterial({ color: 0xffd23f, depthTest: false });
  /** Rendu demandé pour la prochaine image (0 : aucun). */
  private frame = 0;

  constructor(private container: HTMLElement, private bed: Vec3) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    // Aperçu des couches : un plan de coupe horizontal, appliqué à la pièce et aux supports.
    this.renderer.localClippingEnabled = true;
    this.material.clippingPlanes = [this.clip];
    this.supportMat.clippingPlanes = [this.clip];
    container.appendChild(this.renderer.domElement);

    this.scene.background = new THREE.Color('#0a0d11');
    this.camera.up.set(0, 0, 1);
    this.camera.position.set(260, -330, 240);
    this.scene.add(this.camera);
    this.scene.add(new THREE.HemisphereLight(0xffffff, 0x30343c, 1.1));
    const sun = new THREE.DirectionalLight(0xffffff, 1.6);
    sun.position.set(0.4, 0.6, 1);
    this.camera.add(sun);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.set(0, 0, 40);
    // Rendu à la demande : on ne redessine que lorsque quelque chose change (pas de boucle à 60 images/s).
    this.controls.addEventListener('change', () => this.render());

    this.scene.add(this.bedGroup);
    this.measure.renderOrder = 10;
    this.scene.add(this.measure);
    this.buildBed();
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(container);
    this.resize();
    this.initPicking();
  }

  private buildBed(): void {
    this.disposeBed();
    const [bx, by, bz] = this.bed;
    const grid = new THREE.GridHelper(Math.max(bx, by), Math.round(Math.max(bx, by) / 16), 0x5b6675, 0x333a45);
    grid.rotation.x = Math.PI / 2;
    this.bedGroup.add(grid);
    const plate = new THREE.Mesh(new THREE.PlaneGeometry(bx, by), new THREE.MeshBasicMaterial({ color: 0x222831, side: THREE.DoubleSide }));
    plate.position.z = -0.15;
    this.bedGroup.add(plate);
    const box = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(bx, by, bz)), new THREE.LineBasicMaterial({ color: BOX }));
    box.position.z = bz / 2;
    this.bedGroup.add(box);
    this.bedBox = box;
  }

  private disposeBed(): void {
    for (const child of [...this.bedGroup.children] as (THREE.Mesh | THREE.LineSegments)[]) {
      child.geometry.dispose();
      (child.material as THREE.Material).dispose();
      this.bedGroup.remove(child);
    }
  }

  /** Volume réel de la machine (réglages de l'atelier) ; redessiné quand le gérant le change. */
  setBed(bed: Vec3): void {
    if (bed.every((v, k) => v === this.bed[k])) return;
    this.bed = bed;
    this.buildBed();
    this.render();
  }

  /** Cadre du volume en rouge quand la pièce dépasse. */
  setBedAlert(alert: boolean): void {
    (this.bedBox!.material as THREE.LineBasicMaterial).color.setHex(alert ? BOX_ALERT : BOX);
    this.render();
  }

  /** Aperçu des couches : ne montre que ce qui est sous `height` (mm) ; null = toute la pièce. */
  setClip(height: number | null): void {
    this.clip.constant = height ?? Infinity;
    this.render();
  }

  /** Points de mesure (0, 1 ou 2) et le segment qui les relie. */
  setMeasure(points: THREE.Vector3[]): void {
    for (const child of [...this.measure.children]) {
      if ((child as THREE.Line).isLine) (child as THREE.Line).geometry.dispose();
      this.measure.remove(child);
    }
    const r = Math.max(0.6, this.camera.position.distanceTo(this.controls.target) / 250);
    for (const p of points) {
      const dot = new THREE.Mesh(this.markerGeo, this.markerMat);
      dot.position.copy(p);
      dot.scale.setScalar(r);
      this.measure.add(dot);
    }
    if (points.length === 2) this.measure.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(points), this.measureMat));
    this.render();
  }

  private resize(): void {
    const w = this.container.clientWidth, h = this.container.clientHeight;
    if (!w || !h) return;
    this.renderer.setSize(w, h);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    // setSize vient d'effacer le canevas : on redessine tout de suite, sinon le navigateur
    // peindrait une image vide (clignotement pendant qu'on redimensionne la fenêtre).
    this.draw();
  }

  private initPicking(): void {
    const el = this.renderer.domElement;
    let down: [number, number] | null = null;
    el.addEventListener('pointerdown', (e) => (down = [e.clientX, e.clientY]));
    el.addEventListener('pointerup', (e) => {
      if (!down || !(this.pickMode || this.measureMode) || !this.mesh) return;
      if (Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return; // c'était un glisser
      const r = el.getBoundingClientRect();
      const ndc = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      const ray = new THREE.Raycaster();
      ray.setFromCamera(ndc, this.camera);
      const hit = ray.intersectObject(this.mesh)[0];
      if (!hit?.face) return;
      if (this.pickMode) this.onFacePick?.(hit.face.normal.clone());
      else this.onPointPick?.(hit.point.clone());
    });
  }

  /**
   * Demande un rendu : un seul par image affichée, quel que soit le nombre de changements. Un réglage
   * touche la pièce, le cadre, la mesure et les supports à la suite ; dessiner à chaque fois coûtait
   * 4 à 5 rendus complets d'affilée, que le navigateur devait finir avant l'image suivante
   * (près d'une seconde par réglage sans carte graphique, en rendu logiciel).
   */
  render(): void {
    if (this.frame) return;
    this.frame = requestAnimationFrame(() => this.draw());
  }

  /** Dessine maintenant ; un rendu demandé pour la prochaine image devient inutile. */
  private draw(): void {
    cancelAnimationFrame(this.frame);
    this.frame = 0;
    this.renderer.render(this.scene, this.camera);
  }

  /** positions : maillage déjà orienté ; marks : une valeur de MARK par triangle (0 = couleur du filament). */
  setModel(positions: Float32Array, marks: Uint8Array, look: Look): void {
    if (this.mesh) {
      this.scene.remove(this.mesh);
      this.mesh.geometry.dispose(); // libère la mémoire GPU de l'ancien maillage
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geo.computeVertexNormals();
    const base = new THREE.Color(look.color);
    this.material.roughness = look.roughness;
    this.material.metalness = look.metalness;
    const colors = new Float32Array(positions.length);
    for (let t = 0; t < marks.length; t++) {
      const c = MARK_COLORS[marks[t]] ?? base;
      for (let v = 0; v < 3; v++) colors.set([c.r, c.g, c.b], t * 9 + v * 3);
    }
    geo.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    this.mesh = new THREE.Mesh(geo, this.material);
    this.scene.add(this.mesh);
    this.render();
  }

  /** columns : [x, y, zBas, zHaut, …] ; null pour masquer. Une seule passe GPU (instanciation). */
  setSupports(columns: number[] | null, cell: number): void {
    if (this.supports) {
      this.scene.remove(this.supports);
      this.supports.dispose();
      this.supports = null;
    }
    const count = columns ? columns.length / 4 : 0;
    if (columns && count) {
      const inst = new THREE.InstancedMesh(this.supportGeo, this.supportMat, count);
      const m = new THREE.Matrix4();
      const w = cell * 0.5;
      for (let i = 0; i < count; i++) {
        const z0 = columns[i * 4 + 2], z1 = columns[i * 4 + 3];
        m.makeScale(w, w, z1 - z0);
        m.setPosition(columns[i * 4], columns[i * 4 + 1], (z0 + z1) / 2);
        inst.setMatrixAt(i, m);
      }
      this.supports = inst;
      this.scene.add(inst);
    }
    this.render();
  }

  /** Cadre la caméra sur une pièce de dimensions données, posée au centre du plateau. */
  fit(size: Vec3): void {
    const r = Math.max(30, Math.hypot(...size) / 2);
    const d = (r / Math.sin((this.camera.fov * Math.PI) / 360)) * 1.15;
    this.controls.target.set(0, 0, size[2] / 2);
    this.camera.position.copy(new THREE.Vector3(0.6, -0.75, 0.5).normalize().multiplyScalar(d)).add(this.controls.target);
    this.controls.update();
    this.render();
  }

  /** À appeler quand le composant est détruit : libère le contexte WebGL et les écouteurs. */
  dispose(): void {
    cancelAnimationFrame(this.frame);
    this.observer.disconnect();
    this.controls.dispose();
    this.mesh?.geometry.dispose();
    this.supports?.dispose();
    this.material.dispose();
    this.supportGeo.dispose();
    this.supportMat.dispose();
    this.disposeBed();
    this.setMeasure([]);
    this.measureMat.dispose();
    this.markerGeo.dispose();
    this.markerMat.dispose();
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
