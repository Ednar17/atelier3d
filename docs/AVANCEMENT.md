# Avancement du projet Atelier 3D

Mis à jour le 1er décembre 2026 — branche `controle-pieces-deposees`.

Ce document reprend, axe par axe, ce qui était demandé, ce qui est fait, et ce qui reste à vérifier
ou à fournir. Le détail technique est dans [PASSATION.md](PASSATION.md) ; la liste des points à régler
avant l'ouverture est dans [REVUE.md](REVUE.md), section 4.

Légende : **Fait** = livré et testé automatiquement ; **Non vérifié** = livré, mais pas essayé en
conditions réelles sur ce poste.

État des tests au dernier passage : 409 tests serveur, 21 tests du service de tranchage, 170 tests de
l'interface, 78 scénarios (ordinateur et mobile) — tous réussis, couverture 100 %.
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
| Facture à numérotation continue | Fait ; depuis le 4/12, une commande facturée ne se supprime plus (409, l'annuler reste possible) |
| Paiement Stripe derrière une interface remplaçable, webhook signé | Fait (prestataire simulé) |
| Paiement réel | **Aucun paiement réel n'a été vérifié** : aucune clé, aucun compte créé |

## Axe 6 — Tranchage (prix ferme par PrusaSlicer)

| Demande | Statut |
|---|---|
| Contrat du service, file en tâche de fond, cache, prix ferme, signal d'écart, G-code | Fait (testé avec un faux trancheur) |
| Pièces de référence et job CI `tranchage-reference` | Fait : valeurs relevées avec le vrai moteur ; le job est bloquant |
| Image Docker du vrai PrusaSlicer | Fait : PrusaSlicer 2.8.1 (AppImage « older-distros », empreinte vérifiée) sur Debian bookworm, construite et testée en CI |
| Mesures réelles | Image 330 Mo ; tranchage de la potence en 0,5 s (4335 s d'impression, 14,1 g + 4,7 g de supports), de l'équerre en 0,3 s (2604 s, 17,1 g) |
| Orientation conforme à PrusaSlicer, mémoire au tranchage | Non vérifié |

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
| Onglet « Mise en ligne » calculé sur l'état réel du site | Fait ; signale PUBLIC_URL en https sans TRUST_PROXY (4/12) |
| Migrations (Alembic) | Pas nécessaire à ce jour (seulement des ajouts) |
| Job CI de déploiement | Prêt, sans cible |

## Sécurité — revue d'attaque (2 décembre 2026)

| Faille | Statut |
|---|---|
| Payer une pièce au prix déclaré par le navigateur (mesures falsifiables) | Corrigée (4/12) : paiement en ligne seulement quand CHAQUE pièce a son prix ferme, trancheur ou pas (sans trancheur : l'atelier confirme le prix, règlement hors ligne) ; jamais si « prix à confirmer » ; la liste de mise en ligne signale le paiement actif sans trancheur |
| Remplir le disque avec des commandes jamais payées | Corrigée : quota par commande (tenu aussi sous envois simultanés, 4/12), réserve de place libre, commandes impayées effacées après 30 jours (paiement en ligne actif seulement ; une page de paiement ouverte protège 35 jours, recontrôlé au moment d'effacer) |
| Échapper aux limites en changeant X-Forwarded-For | Corrigée (4/12) : uvicorn ne croit jamais ces en-têtes (lancement à la main : `python -m app`) ; l'application seulement avec TRUST_PROXY=1 ; garde-fou sur toutes les commandes des fichiers suivis |
| Paiement reçu pour une commande effacée ou annulée | Corrigée (4/12) : erreur journalisée (référence, montant, « à rembourser »), y compris un deuxième encaissement après « payée » à la main ; alerte dans l'administration à faire |
| Réserve de disque franchie par des envois simultanés de commandes différentes | Ouverte (faible) : contrôle au début de chaque envoi seulement |
| Verrou d'envoi et limites de débit en mémoire | Ouverte : valables pour une seule instance |
| E-mails de confirmation vers n'importe quelle adresse | Corrigée (4/12) : 5 confirmations par heure et par boîte si les e-mails sont actifs (429 au-delà), 20 commandes par heure et par adresse IP, plafond global de 100 confirmations/heure : au-delà, confirmation non envoyée (« failed », gérant et paiement jamais plafonnés) ; un e-mail part tout de suite ou est abandonné (« failed », journalisé), jamais remis à plus tard : plus de file d'attente (4/12, W1), nom de pièce jamais recopié |
| Fichier déposé dont le contenu contredit le format | Corrigée (4/12) : contrôlé pendant la réception (vide, exécutable ou archive, 3MF non zip, STL de taille incohérente — compteur de triangles non exigé —, STEP sans en-tête, binaire sous un format texte, texte UTF-16 pris pour un STL binaire) → 422 |
| Site bloqué par de nombreux envois de fichiers simultanés (500, envois sans réponse) | Corrigée (4/12) : aucune connexion à la base tenue pendant la réception, base interrogée hors boucle, 503 « réessayez » si la base est saturée |
| Session admin fabriquée depuis l'empreinte du mot de passe | Corrigée (4/12) : clé tirée au hasard au démarrage, déconnexion qui révoque le jeton |
| Mot de passe admin deviné depuis de nombreuses machines | Ouverte (faible) : scrypt, 12 caractères minimum, 5 essais par minute et par IP |
| Saturation réseau massive | À parer chez l'hébergeur (pare-feu, CDN) |

## Axe 9 — La pièce en 3D (page de devis)

| Demande | Statut |
|---|---|
| Surplombs peints en rouge selon l'angle réglé, mis à jour à chaque rotation | Fait (existait ; désormais visibles même supports désactivés) |
| Volume réel de la machine dessiné, ce qui dépasse en rouge | Fait : le cadre suit les réglages « Machine », les faces qui dépassent et le cadre passent au rouge |
| Poser une face sur le plateau d'un clic | Fait (existait déjà : bouton « Poser une face ») |
| Comparer 2 ou 3 orientations avec prix et durée | Fait : la moins chère, la plus solide, la plus belle ; prix et durée calculés par le serveur |
| Parois fines localisées | Fait, en version allégée : épaisseur mesurée face par face à la demande ; sur une pièce très détaillée, une partie des faces seulement (signalé) |
| Aperçu des couches | Fait : curseur de coupe horizontale. Le vrai tracé issu de PrusaSlicer n'est pas fait |
| Rendu dans la matière, mesure entre deux points | Fait : couleur et brillance selon la famille de filament ; outil « Mesurer » |

Non vérifié : le rendu sur de vrais téléphones et sur de très gros fichiers (durée du contrôle des
parois au-delà de quelques milliers de faces).

## Prochaine étape : caler le site sur la vraie imprimante

Avant l'ouverture, l'imprimeur déroule la [fiche de test à l'atelier](FICHE-TEST-ATELIER.md) : relire
les réglages de la machine, imprimer quatre pièces avec le G-code produit par le site, comparer durée
et poids réels aux prévisions, ajuster la correction de la durée, et vérifier que la pièce est imprimée
dans l'orientation choisie sur le site (seul point du calcul encore non vérifié).

Les règles d'impression utilisées sont les règles courantes (surplomb à 45°, paroi minimale de
0,8 mm pour une buse de 0,4 mm, prix final par PrusaSlicer). « La plus solide » et « la plus belle »
sont des approximations : la moins haute, et la moins touchée par les supports.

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
