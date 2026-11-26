// Lecture des fichiers STEP dans un web worker.
//
// Pourquoi un worker : la bibliothèque OpenCascade (WebAssembly) fabrique du code à la
// volée, ce que la politique de sécurité de la page interdit. Ce fichier est servi avec
// SA PROPRE politique (voir backend/app/security.py), qui l'autorise ici seulement :
// un worker n'a accès ni à la page, ni au panier, ni aux cookies. En prime, l'analyse
// d'un gros fichier ne fige pas l'interface.
importScripts('occt-import-js.js');

let occt;

self.onmessage = async (event) => {
  try {
    occt ??= await occtimportjs({ locateFile: (file) => file });
    const result = occt.ReadStepFile(new Uint8Array(event.data), { linearUnit: 'millimeter' });
    if (!result.success) throw new Error('STEP illisible');

    let count = 0;
    for (const mesh of result.meshes) count += mesh.index.array.length;
    const positions = new Float32Array(count * 3);
    let o = 0;
    for (const mesh of result.meshes) {
      const p = mesh.attributes.position.array;
      for (const i of mesh.index.array) {
        positions[o++] = p[i * 3];
        positions[o++] = p[i * 3 + 1];
        positions[o++] = p[i * 3 + 2];
      }
    }
    // Transfert sans copie du résultat vers la page.
    self.postMessage({ ok: true, positions }, [positions.buffer]);
  } catch {
    self.postMessage({ ok: false });
  }
};
