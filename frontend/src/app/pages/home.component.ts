import {
  AfterViewInit, ChangeDetectionStrategy, Component, ElementRef, NgZone, OnDestroy,
  computed, effect, inject, signal, viewChild,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { RouterLink } from '@angular/router';
import { Subject, catchError, debounceTime, map, of, switchMap } from 'rxjs';
import * as THREE from 'three';
import { decimal, duration, euro } from '../core/format';
import { Analysis, Vec3, analyze, autoOrient, centerInPlace, openEdges, transform } from '../core/geometry';
import { demoModel, loadModelFile } from '../core/loaders';
import { PrintEstimate, PrintOptions, Transform, PrintQuoteRequest } from '../core/models';
import { Viewer } from '../core/viewer';
import { ApiService } from '../services/api.service';
import { CartService } from '../services/cart.service';

const DOWN = new THREE.Vector3(0, 0, -1);
const AXES: Record<string, THREE.Vector3> = {
  x: new THREE.Vector3(1, 0, 0), y: new THREE.Vector3(0, 1, 0), z: new THREE.Vector3(0, 0, 1),
};

/** Unité dans laquelle le fichier a été dessiné → millimètres. STL et OBJ ne la précisent pas. */
const UNITS: Record<string, number> = { mm: 1, cm: 10, in: 25.4 };
const MIN_WALL = 0.8;   // mm : deux passes de buse, en dessous une paroi ne tient pas
const TINY = 2;         // mm : plus grande dimension en dessous de laquelle on doute de l'unité

@Component({
  selector: 'app-home',
  imports: [RouterLink],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './home.component.html',
})
export class HomeComponent implements AfterViewInit, OnDestroy {
  private api = inject(ApiService);
  private cart = inject(CartService);
  private zone = inject(NgZone);
  private host = viewChild.required<ElementRef<HTMLElement>>('viewerHost');
  private section = viewChild.required<ElementRef<HTMLElement>>('devis');

  euro = euro; duration = duration; decimal = decimal;
  config = this.api.config;

  // ── État de l'écran (signaux : seul ce qui change est redessiné) ──
  fileName = signal('Aucun fichier');
  /** Fichier d'origine de la pièce affichée (null pour l'exemple) : envoyé à l'atelier à la commande. */
  private sourceFile: File | null = null;
  loaded = signal(false);
  loading = signal(false);
  loadError = signal('');
  dragging = signal(false);
  pickMode = signal(false);
  size = signal<Vec3>([0, 0, 0]);
  analysis = signal<Analysis | null>(null);
  estimate = signal<PrintEstimate | null>(null);
  quoteError = signal('');
  /** Demande de devis correspondant aux réglages affichés ; null s'il n'y a rien à chiffrer. */
  private request = computed<PrintQuoteRequest | null>(() => {
    const a = this.analysis();
    const options = this.options();
    if (!a || !options.material || !this.fits()) return null;
    return {
      geometry: { volume: a.volume, area: a.area, height: this.size()[2], supportVolume: a.supportVolume },
      options,
      qty: this.qty(),
    };
  });
  private requestKey = computed(() => JSON.stringify(this.request()));
  /** Réglages auxquels correspond le prix actuellement affiché. */
  private answeredKey = signal('null');
  /**
   * Vrai dès qu'un réglage a changé et tant que le serveur n'a pas répondu pour CES réglages :
   * le prix affiché n'est alors plus à jour. Calculé (et non mis à jour après coup), il est donc
   * exact à l'instant même de la saisie, dans tous les navigateurs.
   */
  quoting = computed(() => this.request() !== null && this.requestKey() !== this.answeredKey());

  rotStep = signal(90);
  unit = signal('mm');
  /** Arêtes ouvertes du fichier chargé ; null = trop gros pour être contrôlé. */
  holes = signal<number | null>(0);
  scale = signal(100);
  supportsOn = signal(true);
  overhang = signal(45);
  material = signal('');
  quality = signal('');
  color = signal('');
  infill = signal(20);
  qty = signal(1);

  bed = computed<Vec3>(() => this.config()?.bed ?? [256, 256, 256]);
  fits = computed(() => this.size().every((v, k) => v <= this.bed()[k]));
  dims = computed(() => (this.loaded() ? this.size().map((v) => decimal(v)).join(' × ') + ' mm' : ''));
  /**
   * Défauts qui rendent le prix ou l'impression douteux. Ils préviennent sans bloquer :
   * l'atelier contrôle de toute façon le fichier avant de fabriquer.
   */
  warnings = computed<string[]>(() => {
    const a = this.analysis();
    if (!a) return [];
    const out: string[] = [];
    const holes = this.holes();
    if (holes === null) out.push('Fichier très détaillé : la fermeture du maillage n’a pas pu être contrôlée.');
    else if (holes > 0) out.push(`Le maillage n’est pas fermé (arêtes ouvertes : ${holes}) : le volume, donc le prix, peut être faux. Réparez le fichier avant de commander.`);
    const wall = (2 * a.volume) / a.area;
    if (wall < MIN_WALL) out.push(`Parois très fines (environ ${decimal(wall)} mm en moyenne) : en dessous de ${decimal(MIN_WALL)} mm, la pièce risque de ne pas s’imprimer.`);
    if (this.unit() === 'mm' && Math.max(...this.size()) < TINY) out.push('Pièce minuscule : le fichier est peut-être en centimètres ou en pouces. Changez l’unité du fichier.');
    return out;
  });
  needsSupports = computed(() => (this.analysis()?.columns.length ?? 0) > 0);
  materialNote = computed(() => this.config()?.materials.find((m) => m.id === this.material())?.note ?? '');
  /** Fiche conseil de la matière choisie, si le gérant en a rédigé une. */
  materialAdvice = computed(() => {
    const m = this.config()?.materials.find((x) => x.id === this.material());
    return m && (m.uses || m.strength || m.heat || m.look) ? m : null;
  });
  materialNames = computed(() => this.config()?.materials.map((m) => m.name).join(' · ') ?? '—');

  // ── État interne non affiché ──
  private viewer?: Viewer;
  private base: Float32Array | null = null;      // maillage d'origine, centré
  private quat = new THREE.Quaternion();          // orientation choisie
  private initialQuat = new THREE.Quaternion();
  private frame = 0;
  private quote$ = new Subject<{ key: string; body: PrintQuoteRequest }>();

  constructor() {
    // Valeurs par défaut dès que le catalogue arrive.
    effect(() => {
      const c = this.config();
      if (!c || this.material()) return;
      this.material.set(c.materials[0]?.id ?? '');
      this.quality.set(c.qualities[0]?.id ?? '');
      this.color.set(c.colors[0]?.id ?? '');
    });

    // Le prix vient du serveur. debounce : un curseur qui glisse ne déclenche qu'un appel ;
    // switchMap : une réponse en retard n'écrase jamais une plus récente.
    this.quote$
      .pipe(
        debounceTime(120),
        switchMap(({ key, body }) => this.api.quotePrint(body).pipe(
          catchError(() => of(null)),
          map((est) => ({ key, est })),
        )),
        takeUntilDestroyed(),
      )
      .subscribe(({ key, est }) => {
        this.answeredKey.set(key);
        this.estimate.set(est);
        this.quoteError.set(est ? '' : 'Prix momentanément indisponible. Réessayez dans un instant.');
      });

    // Tout réglage de prix relance un devis.
    effect(() => {
      const body = this.request();
      if (body) this.quote$.next({ key: this.requestKey(), body });
    });
  }

  ngAfterViewInit(): void {
    // three.js hors de la zone Angular : faire tourner la caméra ne relance pas la détection de changements.
    this.zone.runOutsideAngular(() => {
      this.viewer = new Viewer(this.host().nativeElement, this.bed());
      this.viewer.onFacePick = (normal) => this.zone.run(() => this.layFace(normal));
    });
  }

  ngOnDestroy(): void {
    cancelAnimationFrame(this.frame);
    this.viewer?.dispose();
  }

  /** Orientation et échelle choisies, pour que le trancheur imprime exactement la pièce chiffrée. */
  private transform(): Transform {
    const e = new THREE.Euler().setFromQuaternion(this.quat, 'XYZ');
    const deg = (r: number) => Math.round((r * 180) / Math.PI * 1000) / 1000 + 0;   // + 0 : jamais « -0 »
    return { rotation: [deg(e.x), deg(e.y), deg(e.z)], scale: (this.scale() / 100) * UNITS[this.unit()] };
  }

  private options(): PrintOptions {
    return {
      material: this.material(), quality: this.quality(), color: this.color(),
      infill: this.infill() / 100, withSupports: this.supportsOn(),
    };
  }

  // ── Chargement ──
  async openFile(file: File | undefined | null): Promise<void> {
    if (!file) return;
    this.loadError.set('');
    this.loading.set(true);
    this.section().nativeElement.scrollIntoView({ block: 'start' });
    try {
      this.setModel(await loadModelFile(file), file.name);
      this.sourceFile = file;
    } catch (err) {
      this.loadError.set(err instanceof Error ? err.message : 'Lecture impossible.');
    } finally {
      this.loading.set(false);
    }
  }

  onFileInput(event: Event): void {
    const input = event.target as HTMLInputElement;
    void this.openFile(input.files?.[0]);
    input.value = '';
  }

  onDrop(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(false);
    void this.openFile(event.dataTransfer?.files[0]);
  }

  onDragOver(event: DragEvent): void {
    event.preventDefault();
    this.dragging.set(true);
  }

  loadDemo(): void {
    this.setModel(demoModel(), 'exemple-equerre.stl', new THREE.Quaternion().setFromAxisAngle(AXES['x'], -Math.PI / 2));
    this.sourceFile = null;
  }

  private setModel(positions: Float32Array, name: string, quat = new THREE.Quaternion()): void {
    this.base = centerInPlace(positions);
    this.initialQuat = quat.clone();
    this.quat = quat.clone();
    this.scale.set(100);
    this.unit.set('mm');
    this.holes.set(openEdges(this.base));
    this.fileName.set(name);
    this.estimate.set(null);
    this.loaded.set(true);
    this.updateGeometry();
    this.viewer?.fit(this.size());
  }

  // ── Géométrie : orientation → supports → mesures ──
  private updateGeometry(): void {
    if (!this.base) return;
    const e = new THREE.Matrix4().makeRotationFromQuaternion(this.quat).elements;
    const { pos, size } = transform(this.base, e, (this.scale() / 100) * UNITS[this.unit()]);
    const analysis = analyze(pos, size, this.overhang());
    const hex = this.config()?.colors.find((c) => c.id === this.color())?.hex ?? '#f26b21';
    this.viewer?.setModel(pos, analysis.flags, hex, this.supportsOn());
    this.viewer?.setSupports(this.supportsOn() ? analysis.columns : null, analysis.cell);
    this.size.set(size);
    this.analysis.set(analysis);
    if (!this.fits()) this.estimate.set(null);
  }

  /** Regroupe les recalculs (coûteux) à un seul par image affichée, même si un curseur émet 60 événements/s. */
  private scheduleGeometry(): void {
    cancelAnimationFrame(this.frame);
    this.frame = requestAnimationFrame(() => this.zone.run(() => this.updateGeometry()));
  }

  rotate(axis: 'x' | 'y' | 'z', sign: 1 | -1): void {
    this.quat.premultiply(new THREE.Quaternion().setFromAxisAngle(AXES[axis], (sign * this.rotStep() * Math.PI) / 180));
    this.updateGeometry();
  }

  autoOrient(): void {
    if (!this.base) return;
    this.quat.setFromUnitVectors(new THREE.Vector3(...autoOrient(this.base, this.overhang())), DOWN);
    this.updateGeometry();
    this.viewer?.fit(this.size());
  }

  togglePick(): void {
    this.pickMode.update((v) => !v);
    if (this.viewer) this.viewer.pickMode = this.pickMode();
  }

  private layFace(normal: THREE.Vector3): void {
    this.quat.premultiply(new THREE.Quaternion().setFromUnitVectors(normal.normalize(), DOWN));
    this.togglePick();
    this.updateGeometry();
    this.viewer?.fit(this.size());
  }

  reset(): void {
    this.quat.copy(this.initialQuat);
    this.scale.set(100);
    this.updateGeometry();
    this.viewer?.fit(this.size());
  }

  // ── Réglages ──
  private num(event: Event, min: number, max: number, fallback: number): number {
    const v = Number((event.target as HTMLInputElement).value);
    return Number.isFinite(v) ? Math.min(max, Math.max(min, v)) : fallback;
  }

  setScale(e: Event): void { this.scale.set(this.num(e, 1, 1000, 100)); this.scheduleGeometry(); }
  setUnit(e: Event): void {
    const value = (e.target as HTMLSelectElement).value;
    this.unit.set(Object.hasOwn(UNITS, value) ? value : 'mm');
    this.updateGeometry();
    this.viewer?.fit(this.size());
  }
  setOverhang(e: Event): void { this.overhang.set(this.num(e, 20, 80, 45)); this.scheduleGeometry(); }
  setSupports(e: Event): void { this.supportsOn.set((e.target as HTMLInputElement).checked); this.scheduleGeometry(); }
  setColor(e: Event): void { this.color.set((e.target as HTMLSelectElement).value); this.scheduleGeometry(); }
  setInfill(e: Event): void { this.infill.set(this.num(e, 5, 100, 20)); }
  setQty(e: Event): void { this.qty.set(Math.floor(this.num(e, 1, 500, 1))); }
  select(target: 'material' | 'quality', e: Event): void { this[target].set((e.target as HTMLSelectElement).value); }
  setRotStep(e: Event): void { this.rotStep.set(Number((e.target as HTMLSelectElement).value)); }

  addToCart(): void {
    const a = this.analysis(), c = this.config();
    if (!a || !c || !this.estimate() || this.quoting()) return;
    const options = this.options();
    const details = [
      c.materials.find((m) => m.id === options.material)?.name,
      c.colors.find((x) => x.id === options.color)?.name,
      c.qualities.find((q) => q.id === options.quality)?.label.split(' — ')[1],
      `remplissage ${this.infill()} %`,
      options.withSupports && this.needsSupports() ? 'avec supports' : 'sans support',
      this.size().map((v) => Math.round(v)).join('×') + ' mm',
    ].join(' · ');
    this.cart.add({
      key: `print:${this.fileName()}:${details}`,
      name: this.fileName(),
      details,
      order: {
        type: 'print',
        name: this.fileName(),
        geometry: { volume: a.volume, area: a.area, height: this.size()[2], supportVolume: a.supportVolume },
        options,
        qty: this.qty(),
        transform: this.transform(),
      },
    }, this.sourceFile ?? undefined);
  }
}
