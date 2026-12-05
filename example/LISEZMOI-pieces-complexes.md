# Pièces d'exemple très complexes (5/12)

Ces fichiers servent à éprouver le configurateur : lecture, orientation, supports, parois fines et prix. Ils ne
sont pas suivis par Git (environ 74 Mo) : ne pas les ajouter au dépôt. Pour les garder, on peut versionner
le générateur à la place.

## Les cinq pièces

| Fichier | Ce qu'il éprouve | Triangles | Dimensions (mm) | Volume réel | Le site doit afficher |
|---|---|---|---|---|---|
| `noeud-torique-3-7.stl` | Gros fichier ; un tube qui s'enroule sur lui-même, surplombs partout | 345 600 | 206,1 × 209,0 × 88,0 | 967 cm³ | Aucun avertissement ; parois contrôlées par échantillon. Tourné de 45° autour de Z, il dépasse le plateau (cadre rouge) |
| `tour-engrenages-torsadee.obj` | Format OBJ ; 36 dents, 7 trous, torsion de 225°, taille resserrée au milieu | 458 616 | 96 × 96 × 140 | 522 cm³ | Aucun avertissement |
| `treillis-gyroide.stl` | Le plus lourd (31 Mo) ; une seule paroi d'environ 2,5 mm, fermée, très tourmentée | 641 772 | 100 × 100 × 100 | 256 cm³ | Aucun avertissement |
| `vase-spirale-parois-fines.3mf` | Format 3MF ; parois de 0,6 mm | 282 880 | 114,9 × 114,7 × 180 | 39,1 cm³ | « Parois très fines (environ 0,6 mm) » ; parois en violet après « Repérer les parois fines » |
| `arbre-fractal.stl` | 255 branches en porte-à-faux, 256 volumes qui se recoupent | 106 336 | 103,7 × 180,2 × 184,4 | 64,4 cm³ | Beaucoup de supports ; bouts des branches en violet (parois fines) |

Les quatre premiers sont des volumes d'un seul tenant, sans défaut : chaque arête est partagée par exactement
deux faces, et aucun triangle n'est d'aire nulle.

## Cas limites (`cas-limites/`)

- `treillis-barres-croisees-sale.stl` est **volontairement sale** : 1 944 barres et 729 boules qui se
  traversent, soit 730 volumes, 38 394 arêtes partagées par plus de deux faces et des triangles en double.
- Le site doit afficher « Le maillage n'est pas fermé (arêtes ouvertes : environ 38 000) ».
- Le volume compté est de 182,9 cm³, pour 143,9 cm³ de matière réelle : **+27 %**.

## Mesures dans le vrai configurateur (5/12, PC de Sami, Edge)

Durée de chaque étape et, entre parenthèses, plus long blocage du navigateur. Détail :
`outils/mesure-site-5-12.txt`.

| Fichier | Chargement | Orientation auto | Comparer | Parois fines | Prix |
|---|---|---|---|---|---|
| nœud | 1,5 s (1,2 s) | 0,7 s | 1,5 s (1,4 s) | 0,5 s | 81,85 € |
| tour | 2,4 s (2,1 s) | 0,9 s | 1,6 s (1,5 s) | 0,5 s | 58,98 € |
| gyroïde | 2,1 s (1,8 s) | 1,2 s (1,2 s) | 2,1 s (1,9 s) | 0,6 s | 57,93 € |
| vase | 3,4 s (3,1 s) | 0,6 s | 1,0 s | 0,4 s | 12,90 € |
| arbre | 0,7 s | 0,3 s | 0,4 s | 0,3 s | 22,27 € |

## Trouvailles (non corrigées)

1. **Prix surestimé pour les volumes qui se recoupent.** Le site additionne le volume de chaque volume fermé
   (`analyze`, `geometry.ts`). La matière commune est donc comptée deux fois : **+5,1 %** sur l'arbre,
   **+27 %** sur le treillis sale. Le trancheur, lui, fusionne les volumes : le prix ferme sera plus bas que
   l'estimation.
2. **Le navigateur se fige 1 à 3 s** pendant le chargement des gros fichiers (le pire : le vase, 3,1 s). Il se
   fige aussi pendant « Comparer des orientations » (jusqu'à 1,9 s). Tout tourne sur le fil principal, sans
   travail en arrière-plan.
3. **Le contrôle des parois fines ne regarde qu'un échantillon** au-delà d'environ 3 500 triangles (budget de
   12 millions de tests). Sur le vase, 42 faces seulement sont marquées, alors que presque toute la paroi fait 0,6 mm. Le
   message général « Parois très fines » reste juste.

## Refaire les fichiers à l'identique

Les outils sont dans `outils/`. Ils utilisent le three.js du projet, sans rien télécharger, et l'arbre a une
graine fixe (7). Ces scripts doivent être lancés depuis `frontend/`, pour trouver `three` :

```powershell
Copy-Item example\outils\generer.mjs frontend\zz-generer.mjs; node frontend\zz-generer.mjs example; Remove-Item frontend\zz-generer.mjs
```

- `verifier.mjs` : arêtes, coques, volume compté par le site et volume réel.
- `mesurer-site.mjs` : temps dans le configurateur, avec le site lancé sur le port 8000.
