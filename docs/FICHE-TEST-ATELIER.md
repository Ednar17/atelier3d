# Fiche de test à l'atelier : caler le site sur la vraie imprimante

À faire **avant l'ouverture au public**, par la personne qui imprime. Durée : une à deux journées
d'impression, dont une heure de saisie. Ni le site ni PrusaSlicer ne peuvent deviner la vitesse
réelle d'une machine ; seules de vraies impressions le peuvent.

Matériel : l'imprimante, une bobine de PLA, une balance de cuisine précise au gramme, un
chronomètre (ou l'écran de l'imprimante), un pied à coulisse.

---

## Étape 1 — Relire les réglages de la machine (15 min)

Administration → onglet **Machine**. Comparer chaque valeur avec la machine et le profil habituel
de l'imprimeur, et corriger :

| Réglage | À vérifier |
|---|---|
| Plateau : largeur, profondeur, hauteur maximale | Volume **utile** réel (souvent un peu moins que la fiche du fabricant) |
| Largeur d'extrusion | Celle du profil habituel (0,42 à 0,45 mm pour une buse de 0,4) |
| Nombre de périmètres | Celui imprimé d'habitude (2 ou 3) |
| Vitesse moyenne réelle | Vitesse **moyenne**, accélérations comprises — pas la vitesse maximale de la fiche |
| Temps perdu par couche, chauffe et calibration | Mesurer une fois au chronomètre |
| Densité des supports | Celle du profil habituel |
| Écart toléré | 15 % par défaut : au-delà, la commande est marquée « prix à confirmer » |
| Correction de la durée | Laisser à 1 pour l'instant : elle se règle à l'étape 4 |

## Étape 2 — Commander quatre pièces de test sur le site (15 min)

Sur la page de devis, en PLA, qualité standard, remplissage 20 %, **sans changer l'orientation
proposée**. Noter pour chacune le **poids**, la **durée** et le **prix** affichés.

| # | Pièce | Pourquoi |
|---|---|---|
| 1 | `example/equerre.step` | Pièce simple, sans support |
| 2 | `example/potence.stl` | Avec supports |
| 3 | Un cube de 20 mm (n'importe quel « calibration cube ») | Contrôle des dimensions |
| 4 | Une pièce réelle typique d'un client | Cas concret |

Valider les commandes (paiement de test ou commande sans paiement) : chacune est alors tranchée par
PrusaSlicer. Dans l'onglet **Commandes**, noter le **prix ferme**, la durée et le poids issus du
tranchage, et télécharger le **G-code** de chaque pièce.

## Étape 3 — Imprimer avec le G-code du site, et mesurer

Imprimer **le G-code téléchargé depuis l'administration** (pas un fichier retranché à la main) :
c'est lui qui prouve que le site imprime exactement la pièce chiffrée.

Pour chaque pièce, noter :

| # | Durée affichée | Durée tranchage | **Durée réelle** | Poids affiché | Poids tranchage | **Poids réel** (supports retirés et pesés à part) | Orientation sur le plateau = celle du site ? |
|---|---|---|---|---|---|---|---|
| 1 | | | | | | | oui / non |
| 2 | | | | | | | oui / non |
| 3 | | | | | | | oui / non |
| 4 | | | | | | | oui / non |

Pour le cube de 20 mm, mesurer les trois côtés au pied à coulisse (écart attendu : ± 0,2 mm).

## Étape 4 — Ajuster

- **Durée** : calculer, sur les quatre pièces, *durée réelle ÷ durée du tranchage* et en faire la
  moyenne. Saisir ce nombre dans **Correction de la durée** (entre 0,5 et 3). Exemple : 1 h 12 réelles
  pour 1 h prévue → 1,2.
- **Poids** : un écart de plus de 10 % sur toutes les pièces indique une densité de filament ou une
  largeur d'extrusion à corriger (onglet **Matières** ou **Machine**).
- **Orientation** : si une pièce n'est **pas** imprimée dans la position choisie sur le site, le
  signaler au développeur **avant l'ouverture** : le prix ferme serait alors calculé sur une autre
  position (point « non vérifié » de `docs/PASSATION.md`, section 4 septies).
- **Dimensions** : un écart de plus de 0,3 mm relève du réglage de la machine, pas du site.

## Étape 5 — Contrôler (30 min)

Recommander la pièce 4 sur le site après les réglages : la durée affichée doit être à moins de
15 % de la durée réelle mesurée. Sinon, recommencer l'étape 4 avec plus de pièces.

## À renvoyer au développeur

Le tableau de l'étape 3 rempli, la valeur retenue pour la correction de la durée, et toute pièce
imprimée dans une autre orientation que celle du site.
