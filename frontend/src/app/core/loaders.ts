// Lecture des fichiers client → Float32Array (9 nombres par triangle, en mm).
// Tout se passe dans le navigateur : le fichier n'est envoyé nulle part.
import * as THREE from 'three';
import { ThreeMFLoader } from 'three/examples/jsm/loaders/3MFLoader.js';
import { OBJLoader } from 'three/examples/jsm/loaders/OBJLoader.js';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';

const OCCT = 'occt/'; // copié depuis node_modules au build (voir angular.json), version figée
export const MAX_FILE_BYTES = 100 * 1024 * 1024;
export const ACCEPTED = ['stl', 'stp', 'step', '3mf', 'obj'];

const STEP_TIMEOUT_MS = 120_000;
let stepWorker: Worker | undefined;

function parseStl(buffer: ArrayBuffer): Float32Array {
  // STLLoader produit toujours un maillage non indexé : 9 nombres par triangle.
  return new Float32Array(new STLLoader().parse(buffer).getAttribute('position').array);
}

/**
 * Lit un fichier STEP dans un web worker (OpenCascade en WebAssembly, ~7 Mo, chargé au premier
 * fichier STEP seulement). Le worker a sa propre politique de sécurité : voir public/occt/step-worker.js.
 */
function parseStep(buffer: ArrayBuffer): Promise<Float32Array> {
  return new Promise<Float32Array>((resolve, reject) => {
    const worker = (stepWorker ??= new Worker(OCCT + 'step-worker.js'));
    const fail = () => {
      // Worker dans un état inconnu : on le jette, le prochain fichier en créera un neuf.
      worker.terminate();
      stepWorker = undefined;
      reject(new Error('STEP illisible'));
    };
    const timer = setTimeout(fail, STEP_TIMEOUT_MS);
    worker.onmessage = (e: MessageEvent<{ ok: boolean; positions?: Float32Array }>) => {
      clearTimeout(timer);
      if (e.data.ok && e.data.positions) resolve(e.data.positions);
      else reject(new Error('STEP illisible'));
    };
    worker.onerror = () => {
      clearTimeout(timer);
      fail();
    };
    worker.postMessage(buffer, [buffer]); // transfert sans copie
  });
}

/**
 * Rassemble tous les maillages d'un objet three.js (3MF, OBJ : plusieurs pièces possibles,
 * chacune avec sa position) en une seule soupe de triangles, positions appliquées.
 */
function soup(root: THREE.Object3D): Float32Array {
  root.updateMatrixWorld(true);
  const parts: Float32Array[] = [];
  root.traverse((node) => {
    const mesh = node as THREE.Mesh;
    if (!mesh.isMesh) return; // groupes, lignes et points ne s'impriment pas
    const geometry = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry.clone();
    geometry.applyMatrix4(mesh.matrixWorld);
    parts.push(geometry.getAttribute('position').array as Float32Array);
  });
  const out = new Float32Array(parts.reduce((total, part) => total + part.length, 0));
  let at = 0;
  for (const part of parts) {
    out.set(part, at);
    at += part.length;
  }
  return out;
}

const PARSERS: Record<string, (buffer: ArrayBuffer) => Float32Array | Promise<Float32Array>> = {
  stl: parseStl,
  stp: parseStep,
  step: parseStep,
  '3mf': (buffer) => soup(new ThreeMFLoader().parse(buffer)),
  obj: (buffer) => soup(new OBJLoader().parse(new TextDecoder().decode(buffer))),
};

export async function loadModelFile(file: File): Promise<Float32Array> {
  const ext = file.name.split('.').pop()!.toLowerCase();
  if (!ACCEPTED.includes(ext)) throw new Error('Format non pris en charge. Utilisez un fichier STL, STEP, STP, 3MF ou OBJ.');
  if (file.size > MAX_FILE_BYTES) throw new Error('Fichier trop volumineux (100 Mo maximum).');
  const buffer = await file.arrayBuffer();
  let pos: Float32Array;
  try {
    pos = await PARSERS[ext](buffer);
  } catch {
    // Le détail technique de l'analyseur n'aide pas le client : message unique et clair.
    throw new Error('Ce fichier est illisible ou endommagé.');
  }
  if (pos.length < 9 || pos.some((v) => !Number.isFinite(v))) throw new Error('Ce fichier ne contient pas de géométrie exploitable.');
  return pos;
}

/** Pièce d'exemple : une équerre en T, extrudée, qui demande des supports une fois debout. */
export function demoModel(): Float32Array {
  const s = new THREE.Shape();
  [[-30, 0], [30, 0], [30, 8], [6, 8], [6, 50], [-6, 50], [-6, 8], [-30, 8]].forEach(([x, y], i) => (i ? s.lineTo(x, y) : s.moveTo(x, y)));
  // ExtrudeGeometry est déjà non indexée.
  return new Float32Array(new THREE.ExtrudeGeometry(s, { depth: 24, bevelEnabled: false }).getAttribute('position').array);
}
