# Architecture — Atelier 3D

## 1. Vue d'ensemble

```mermaid
flowchart LR
  subgraph Client["Navigateur / téléphone (PWA)"]
    UI["Angular 22<br/>pages Devis et Boutique"]
    GEO["Moteur 3D (three.js)<br/>orientation, supports, mesures"]
    WK["Web worker isolé<br/>lecture STEP (WebAssembly)"]
    SW["Service worker<br/>installation, hors connexion"]
  end

  subgraph Cloud["Cloud"]
    CDN["CDN + WAF<br/>HTTPS, anti-DDoS, limite de débit"]
    APP["Conteneurs FastAPI (≥ 2, affinité de session admin)<br/>API + front compilé"]
    DB[("PostgreSQL managé<br/>catalogue, commandes")]
    OBJ[("Stockage objet privé<br/>fichiers clients")]
    Q["File de tâches"]
    WRK["Worker d'analyse<br/>re-mesure des fichiers"]
    SEC["Coffre à secrets"]
    LOG["Journaux, métriques, alertes"]
  end

  PAY["Prestataire de paiement<br/>(page hébergée)"]

  UI --> GEO --> WK
  UI -- "HTTPS /api" --> CDN --> APP
  APP --> DB
  APP -. "URL d'envoi signée" .-> OBJ
  UI -. "envoi direct du fichier" .-> OBJ
  APP --> Q --> WRK --> OBJ
  WRK --> DB
  APP -- "crée la session" --> PAY
  PAY -- "webhook signé" --> APP
  SEC --> APP
  APP --> LOG
```

Traits pleins : **ce qui existe et est testé aujourd'hui**. Traits pointillés et blocs
*stockage objet, file, worker d'analyse, paiement* : **cible**, à construire (voir § 5).

## 2. Ce que fait chaque partie

| Partie | Rôle | Où |
|---|---|---|
| Front Angular | Affichage, visionneuse 3D, panier. Ne calcule **aucun prix**. | `frontend/src/app` |
| Moteur géométrique | Volume, surface, surplombs, colonnes de support, orientation automatique, contrôle de fermeture du maillage. Fonctions pures. | `frontend/src/app/core/geometry.ts` |
| Worker STEP | Lit les fichiers STEP hors du fil principal, avec sa propre politique de sécurité. | `frontend/public/occt/step-worker.js` |
| API FastAPI | Catalogue, devis, chiffrage et enregistrement des commandes. | `backend/app/main.py` |
| Moteur de prix | Matière, temps machine, supports, remises. Fonctions pures, centimes entiers. | `backend/app/pricing.py` |
| Validation | Schémas stricts : types exacts, bornes, champs inconnus refusés. | `backend/app/schemas.py` |
| Catalogue en mémoire | Copie des tarifs et du catalogue, relue au plus une fois par minute. | `backend/app/catalog.py` |
| Administration | Écran `/admin` et son API : tarifs, catalogue, commandes. | `backend/app/admin.py`, `frontend/src/app/pages/admin.component.ts` |
| Base de données | PostgreSQL (SQLite accepté en développement). | `backend/app/models.py`, `db.py` |

### Flux d'un devis

1. Le fichier est lu **dans le navigateur** (il ne quitte pas le poste du client tant qu'il ne commande pas).
2. Le moteur géométrique mesure la pièce dans l'orientation choisie.
3. Le front envoie ces mesures et les réglages à `POST /api/quotes/print`.
4. Le serveur calcule le prix à partir de **ses** tarifs et le renvoie.

### Flux d'une commande

1. Le panier ne contient que des références et des quantités.
2. `POST /api/orders` : le serveur valide, **recalcule tous les montants**, enregistre la
   commande (`pending_payment`) et ses lignes dans **une seule transaction**, la valide,
   puis seulement renvoie le numéro et le total. Toute erreur annule l'ensemble.
3. S'il y a des pièces sur mesure, la réponse contient un jeton d'envoi (valable une heure).
   Le navigateur envoie alors le fichier d'origine de chaque pièce
   (`PUT /api/orders/{id}/files/{n}`) ; le serveur le range sous un nom aléatoire dans un dossier
   privé (`UPLOAD_DIR`). Seul l'administrateur peut le télécharger. Un envoi raté n'annule pas la
   commande : l'atelier demande alors le fichier au client.

## 3. Sécurité

| Risque | Parade en place | Vérifié par |
|---|---|---|
| Prix modifié côté client | Aucun champ de prix accepté en entrée ; tout est recalculé côté serveur | `test_schemas.py`, `06-commande.feature` |
| Injection SQL | ORM à requêtes paramétrées ; identifiants limités à `[a-z0-9-]` | `test_api.py` |
| XSS (nom de fichier, catalogue) | Interpolation Angular ; CSP sans `unsafe-inline` ni `unsafe-eval` sur la page | `06-commande.feature`, `systeme.spec.mjs` |
| Code généré par la lib STEP | Confiné dans un web worker servi avec une CSP dédiée | `systeme.spec.mjs`, `test_api.py` |
| Requêtes venant d'un autre site | En-tête `Origin` contrôlé sur toute écriture ; aucun cookie de session | `test_api.py` |
| Détournement d'hôte | Liste d'hôtes autorisés (`ALLOWED_HOSTS`) | `test_api.py` |
| Saturation | Corps limité à 64 Ko, limite de débit par adresse, quantités et lignes bornées | `test_api.py` |
| Fuite d'information | Erreurs génériques, pas d'écho des entrées, documentation interactive désactivée | `test_api.py` |
| Lecture de fichiers serveur | Seul le dossier du front compilé est servi | `test_api.py`, `systeme.spec.mjs` |
| Clickjacking, reniflage de type | `frame-ancestors 'none'`, `X-Frame-Options`, `nosniff` | `test_api.py` |
| Transport | HSTS dès que le service est derrière un proxy HTTPS (`TRUST_PROXY=1`) | `test_api.py` |
| Conteneur compromis | Utilisateur non-root, système de fichiers en lecture seule, aucune capacité | `Dockerfile`, `docker-compose.yml` |
| Secrets | Aucun dans le code ; variables d'environnement / coffre à secrets | `.env.example`, job « secrets » (Gitleaks) |
| Accès à l'administration | Empreinte scrypt du mot de passe, jeton signé à durée limitée, cookie `HttpOnly` + `SameSite=Strict` limité à `/api/admin`, 5 essais par minute, 404 si non configurée | `test_admin.py`, `08-administration.feature` |
| Saisie de l'administrateur | Schémas stricts (bornes, formats, champs inconnus refusés), caractères de contrôle retirés, affichage par interpolation | `test_admin.py` |
| Écriture à moitié faite | Transaction validée avant la réponse, annulée à la moindre erreur | `test_cache_transactions.py` |
| Dépendance vulnérable | `pip-audit`, `npm audit` et Trivy à chaque pipeline | `.github/workflows/ci.yml` |

### Limites connues — à traiter avant d'encaisser de l'argent

1. **Mesures déclarées par le navigateur.** Le prix d'une pièce sur mesure repose sur des
   mesures calculées côté client. Chaque ligne « impression » est donc marquée
   `verified = false`. Avant paiement réel : envoyer le fichier au stockage objet et
   refaire la mesure côté serveur (worker d'analyse), puis comparer.
2. **Paiement non branché.** Utiliser une page de paiement hébergée par le prestataire
   (le site ne voit jamais de numéro de carte), avec un montant créé par le serveur et une
   confirmation par webhook signé. Ne jamais marquer une commande payée sur la foi du navigateur.
3. **Dépendances à tenir à jour.** Le front est en Angular 22 et `npm audit` ne signale
   aucune vulnérabilité à la date de la mise à jour. Relancer `npm audit` régulièrement
   (ou l'automatiser en CI) et suivre les versions correctives.
4. **Pas de comptes clients ni de suivi des commandes.** L'administration règle les tarifs et
   le catalogue et affiche les commandes, mais ne change pas leur état et ne stocke aucune
   coordonnée. L'ajout de comptes clients imposera authentification, RGPD et contrôle d'accès.
5. **Un seul compte administrateur**, sans double authentification. Le jeton de session est signé
   avec une clé tirée au hasard au démarrage (jamais écrite) : la déconnexion le révoque, changer le
   mot de passe les ferme tous, un redémarrage aussi ; avec plusieurs instances, affinité nécessaire.
6. **Limite de débit en mémoire.** Correcte pour une instance ; avec plusieurs, la déplacer
   dans le WAF ou un Redis partagé. Même remarque pour le cache du catalogue : une autre
   instance met jusqu'à 60 s à voir une modification.
7. **Migrations.** Le schéma est créé au démarrage (`create_all`), qui n'altère pas une table
   existante. Dès la première mise en production, passer à Alembic.

## 4. Choix d'ingénierie et d'optimisation

| Choix | Pourquoi |
|---|---|
| Une seule source de vérité pour les prix (serveur) | Sécurité et cohérence : aucun calcul dupliqué entre front et back |
| Fonctions pures pour la géométrie et les prix | Testables sans navigateur ni base, résultats reproductibles |
| Montants en centimes entiers, arrondi `Decimal` | Aucune dérive d'arrondi flottant |
| Projection des triangles sur une grille (supports) | Coût linéaire : 200 000 triangles analysés en moins d'une seconde |
| Rendu 3D à la demande + instanciation GPU des supports | Pas de boucle à 60 images/s, une seule passe pour des milliers de colonnes |
| `debounce` + `switchMap` sur les devis | Un curseur qui glisse = un appel ; une réponse en retard n'écrase jamais la bonne |
| Recalculs regroupés par image (`requestAnimationFrame`) | L'interface reste fluide pendant les réglages |
| Chargement différé des pages | La boutique ne télécharge pas le moteur 3D (testé : < 400 Ko de scripts) |
| Lecture STEP dans un worker, transfert sans copie | L'interface ne se fige pas sur un gros fichier |
| Signaux Angular + `OnPush`, three.js hors zone | Seul ce qui change est redessiné |
| Fichiers à empreinte en cache un an, devis et commandes en `no-store` | Rechargements instantanés, jamais de devis périmé |
| Catalogue gardé en mémoire 60 s (`CATALOG_TTL_SECONDS`) et cachable par le CDN | Un devis ne lit plus la base ; 4 requêtes SQL par minute au lieu de 3 à 4 par appel (testé) |
| Sonde `/healthz` sans accès à la base, `/readyz` avec | La sonde périodique ne coûte rien et laisse une base facturée à l'usage se mettre en veille |
| Commande validée (`commit`) avant la réponse, annulée à la moindre erreur | Une commande et ses lignes sont écrites ensemble ou pas du tout ; jamais de « succès » annoncé pour un enregistrement raté (testé) |
| Application presque sans état (sauf sessions admin, limites de débit et verrous, en mémoire) | Mise à l'échelle horizontale par ajout de conteneurs, avec affinité de session pour /api/admin (depuis le 4/12) |
| Fabrique d'application + injection de la configuration | Chaque test démarre une application neuve sur une base vide |
| Compression gzip des réponses de plus de 1 Ko | Scripts, lecteur STEP et catalogue voyagent 3 à 4 fois plus légers (testé) |
| Jointure commandes + lignes dans l'administration | Une requête au lieu d'une par commande (testé) |
| Index sur la date des commandes | La liste des commandes récentes ne parcourt pas toute la table |

## 5. Déploiement cloud

L'application est un **conteneur** qui se déploie tel quel sur tout service de conteneurs managé,
avec une base PostgreSQL managée. Elle n'est plus sans état : la clé des sessions admin vit en mémoire
(4/12) ; avec plusieurs conteneurs, une affinité de session est nécessaire, sinon le gérant est déconnecté
au hasard (limites de débit et verrous d'envoi restent aussi propres à chaque conteneur).

| Brique | Rôle | Exemples équivalents |
|---|---|---|
| CDN + WAF | HTTPS, cache des fichiers statiques, filtrage, limite de débit | Cloudflare · CloudFront + AWS WAF · Azure Front Door |
| Conteneurs | 2 instances minimum, mise à l'échelle sur la charge, sonde `/healthz` | Cloud Run · ECS Fargate · Azure Container Apps · Scaleway Containers |
| PostgreSQL managé | Sauvegardes automatiques, réseau privé, chiffrement au repos | Cloud SQL · RDS · Azure Database · Scaleway Managed DB |
| Stockage objet | Fichiers clients, bucket privé, URL signées à durée courte | GCS · S3 · Blob Storage |
| File + worker | Re-mesure serveur des fichiers, envoi d'e-mails | Cloud Tasks · SQS · Service Bus |
| Coffre à secrets | `DATABASE_URL`, clés du prestataire de paiement | Secret Manager · Key Vault |
| Observabilité | Journaux structurés, alertes sur taux d'erreur et latence | Cloud Logging · CloudWatch · Grafana |
| CI/CD | En place : `.github/workflows/ci.yml` (qualité → tests → sécurité → image → e2e → livraison), voir [DEVELOPPEMENT.md](DEVELOPPEMENT.md) | GitHub Actions |

Variables d'environnement en production :

```
DATABASE_URL=postgresql+psycopg://…      # depuis le coffre à secrets
ALLOWED_HOSTS=votre-domaine.fr
TRUST_PROXY=1                            # le service est derrière le répartiteur de charge
```

## 6. Sur téléphone

Le site est une **application web progressive** : sur Android comme sur iOS, « Ajouter à
l'écran d'accueil » l'installe avec son icône, en plein écran, et elle redémarre hors
connexion (les prix, eux, exigent toujours le réseau). Aucune publication sur les stores
n'est nécessaire. Si une présence sur les stores devient utile, la même application
s'emballe avec Capacitor sans réécriture.

## 7. Stratégie de tests

| Niveau | Outil | Portée | Commande |
|---|---|---|---|
| Unitaire et fonctionnel (back) | pytest, 169 tests | Prix, validation, API, base, transactions, cache, administration, défenses HTTP | `npm run test:backend` |
| Unitaire (front) | Jasmine / Karma, 98 tests | Géométrie, supports, fichiers, visionneuse, panier, pages, administration | `npm run test:front` |
| Système | Playwright, 28 tests | Navigateur + API + base ; sécurité, performance, hors connexion ; ordinateur et mobile | `npm run test:system` |
| Acceptation | Cucumber (Gherkin, français), 51 scénarios | Parcours du client et du gérant | `npm run test:acceptance` et `:mobile` |
| Image livrée | Les deux précédents, contre Docker + PostgreSQL | Ce qui sera réellement déployé | `npm run test:docker` |

La couverture de code est exigée à 100 % (lignes et branches) pour le backend comme pour le front.


## Moteur de tranchage (prix ferme)

Service séparé (`slicer/`), dans son propre conteneur, sur le réseau interne : le site ne connaît que
ce contrat — entrée : fichier + réglages (matière, couche, remplissage, supports, orientation,
échelle, machine) ; sortie : secondes, grammes de pièce, grammes de supports, version du moteur (et
le G-code). Côté site : `backend/app/slicing.py` (interface `Slicer`, client `HttpSlicer`, file
`SliceQueue`). Le fichier de configuration du moteur est généré des réglages de l'administration
(machine, matières, qualités) : rien n'est saisi deux fois.

**Choix du moteur : PrusaSlicer en mode console.** Seul des trois à publier un binaire Linux officiel
prêt à l'emploi (AppImage, version épinglée, empreinte vérifiable) avec une interface en ligne de
commande stable ; CuraEngine n'existe qu'en sources à compiler (chaîne Conan) et OrcaSlicer n'a pas
de mode console documenté. Contrepartie : le binaire dépend de GTK et d'OpenGL, l'image est plus
lourde qu'avec un moteur purement console.

**Licence** : PrusaSlicer est sous une licence libre à réciprocité forte (voir son dépôt officiel). Il reste un programme distinct, appelé par sa ligne de
commande depuis `slicer/service.py` (code du projet) ; aucun fichier du moteur n'est dans le dépôt
ni lié au site. Le contrôle `ci/check_licences.py` porte sur les sources du dépôt et les dépendances
livrées avec le site : il ne voit pas le moteur, et c'est normal ; l'image du service, elle, contient
ce programme, à redistribuer avec ses conditions (lien vers les sources officielles) si elle est
publiée.

Parcours : aucun tranchage avant la commande ; à la réception du fichier, la ligne part dans une file
en tâche de fond (parallélisme `SLICER_CONCURRENCY`, 1 par défaut) ; empreinte fichier + réglages +
version du moteur → jamais deux fois le même tranchage (`slice_cache`) ; limites de durée, de mémoire et
de processeur, dossier de travail effacé, processus tué au dépassement (dans le service). Prix ferme
noté sur la ligne (`verified` vrai) ; écart au-delà du seuil réglable → « prix à confirmer », le
montant ne change jamais seul. Service absent : comportement d'avant (estimation, mesures à vérifier).
