# Avancement du projet Atelier 3D

Mis à jour le 1er décembre 2026 — branche `controle-pieces-deposees`.

Ce document reprend, axe par axe, ce qui était demandé, ce qui est fait, et ce qui reste à vérifier
ou à fournir. Le détail technique est dans [PASSATION.md](PASSATION.md) ; la liste des points à régler
avant l'ouverture est dans [REVUE.md](REVUE.md), section 4.

Légende : **Fait** = livré et testé automatiquement ; **Non vérifié** = livré, mais pas essayé en
conditions réelles sur ce poste.

État des tests au dernier passage : 408 tests serveur, 21 tests du service de tranchage, 153 tests de
l'interface, 55 tests système, 72 scénarios (ordinateur et mobile) — tous réussis, couverture 100 %.
Un scénario est sauté en CI sur iPhone seulement, en attendant d'être revu : « Une commande envoyée
garde l'adresse pour le gérant » (voir PASSATION.md, « Scénario mis de côté »).
Les tests Docker (`npm run test:docker`) n'ont pas pu être lancés (moteur Docker arrêté sur le poste).

## Axe 2 — Prix et réglages de la machine

| Demande | Statut |
|---|---|
| Réglages de la machine (plateau, vitesses…) en base, modifiables dans l'administration | Fait (onglet « Machine ») |
| Coefficient de correction de la durée (0,5 à 3) | Fait |
| Taille du plateau vérifiée par le serveur au chiffrage | Fait |
| Tests, README, passation | Fait |

## Axe 3 — Envoi du fichier 3D à la commande

| Demande | Statut |
|---|---|
| Envoi du fichier avec un jeton à usage unique, taille limitée, stockage privé | Fait |
| Téléchargement par le gérant, effacement (RGPD) | Fait |
| Fichier absent : commande acceptée, mention « fichier à demander au client » | Fait |
| Envoi d'un fichier proche de la limite (100 Mo) | Non vérifié |

## Axe 4 — Suivi des commandes

| Demande | Statut |
|---|---|
| États de commande et passages autorisés | Fait |
| Page de suivi publique (lien personnel) | Fait |
| E-mails au client, envoyés après enregistrement | Fait (SMTP simulé) — **aucun envoi réel vérifié** |

## Axe 5 — Livraison, TVA, facture, paiement

| Demande | Statut |
|---|---|
| Frais de livraison, TVA (HT / TVA / TTC) | Fait |
| Facture à numérotation continue | Fait |
| Paiement Stripe derrière une interface remplaçable, webhook signé | Fait (prestataire simulé) |
| Paiement réel | **Aucun paiement réel n'a été vérifié** : aucune clé, aucun compte créé |

## Axe 6 — Tranchage (prix ferme par PrusaSlicer)

| Demande | Statut |
|---|---|
| Contrat du service, file en tâche de fond, cache, prix ferme, signal d'écart, G-code | Fait (testé avec un faux trancheur) |
| Pièces de référence et job CI `tranchage-reference` | Fait. Le job est sauté (avec un avertissement) tant que PrusaSlicer n'est pas fourni ; ensuite, il échouera tant que les valeurs de référence ne sont pas enregistrées |
| Image Docker du vrai PrusaSlicer | **Non construite** : adresse et empreinte SHA-256 de PrusaSlicer à fournir |
| Mesures réelles (taille d'image, mémoire, durée) et orientation conforme à PrusaSlicer | Non vérifié |

## Axe 7 — Vitrine

| Demande | Statut |
|---|---|
| Réalisations (galerie), délais, fiches matières | Fait (onglet « Vitrine ») |
| Pages légales (« à compléter » tant qu'elles sont vides) | Fait — textes à rédiger |
| Référencement (titres, robots.txt, sitemap, données structurées) | Fait |
| Poids des pages | Mesuré : accueil 96,41 → 98,45 ko transférés (+2 %) |
| Photos de plus de 2 Mo | Refusées, pas redimensionnées |

## Axe 8 — Préparation de la mise en ligne

| Demande | Statut |
|---|---|
| HTTPS par Caddy, activé par le nom de domaine (question dans l'installateur) | Fait — **non vérifié avec un vrai certificat** |
| Sauvegardes nocturnes avec rotation, restauration | Fait — non vérifié en réel (Docker arrêté) |
| Contrôles de santé, limites mémoire, journaux bornés | Fait |
| Onglet « Mise en ligne » calculé sur l'état réel du site | Fait |
| Migrations (Alembic) | Pas nécessaire à ce jour (seulement des ajouts) |
| Job CI de déploiement | Prêt, sans cible |

## Ce que le client doit fournir ou décider

- Hébergeur et nom de domaine (DNS pointé vers le serveur).
- Clés Stripe et déclaration du webhook.
- Serveur d'envoi d'e-mails (SMTP).
- Régime de TVA, tarifs d'envoi, poids des produits.
- Raison sociale, adresse, SIRET (factures).
- Textes légaux (mentions, CGV, confidentialité), à faire valider par son conseil.
- Photos de vraies réalisations, présentation, coordonnées.

Côté développeur : construire l'image de tranchage, enregistrer les valeurs de référence, lancer
`npm run test:docker` et un essai réel en HTTPS sur le serveur choisi.
