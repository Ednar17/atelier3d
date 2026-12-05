# Développement — Atelier 3D

Backend **FastAPI** (Python 3.12) + **PostgreSQL**, front **Angular 22**, scénarios
d'acceptation en **Gherkin**. Architecture et sécurité : [ARCHITECTURE.md](ARCHITECTURE.md).

## Installation sans Docker

Prérequis : Python 3.12, **Node 22.22 ou plus récent**, Edge ou Chrome pour les tests.

```
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements-dev.txt    # Windows
npm ci
npm --prefix frontend ci
```

Si une version plus ancienne de Node est la version par défaut de la machine, placez Node 22
en tête du `PATH` avant `npm run build` ou `npm test`.

## Lancer

```
npm run build      # compile le front Angular
npm start          # http://localhost:8000
```

Sans réglage, une base SQLite locale est créée. Variables d'environnement (voir `.env.example`) :

| Variable | Rôle | Défaut |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://utilisateur:motdepasse@hote:5432/base` | SQLite locale |
| `ADMIN_PASSWORD_HASH` | Empreinte du mot de passe d'administration (`python -m app.admin_password` depuis `backend/`) | vide : `/admin` désactivé |
| `ADMIN_SESSION_HOURS` | Durée d'une session d'administration | 8 |
| `CATALOG_TTL_SECONDS` | Durée de vie du catalogue en mémoire et en cache HTTP | 60 |
| `ALLOWED_HOSTS` | Noms de domaine servis | localhost |
| `TRUST_PROXY` | `1` derrière un répartiteur de charge HTTPS ; sinon X-Forwarded-* ignorés. uvicorn est toujours lancé avec `--no-proxy-headers` (image, `npm start`, tests e2e) : seule l'application lit ces en-têtes (garde-fou : `backend/tests/unit/test_lancement.py`). Lancement à la main : `python -m app --port 8000` depuis `backend/` (jamais `uvicorn` seul : il croirait ces en-têtes venant de 127.0.0.1) | 0 |
| `RATE_LIMIT_PER_MINUTE`, `ORDER_LIMIT_PER_MINUTE`, `ADMIN_LOGIN_LIMIT_PER_MINUTE` | Limites de débit par adresse | 300, 10, 5 |

Développement front avec rechargement à chaud : `npm start` dans un terminal,
`npm --prefix frontend start` dans un autre, puis http://localhost:4200.

## Tests

```
npm test                         # tout, dans l'ordre (échoue à la première suite en erreur)
npm run test:backend             # pytest : unitaires + fonctionnels, couverture exigée à 100 %
npm run test:front               # Jasmine/Karma, couverture exigée à 100 %
npm run test:system              # Playwright : sécurité, intégration, performance, hors connexion
npm run test:acceptance          # scénarios Gherkin, ordinateur
npm run test:acceptance:mobile   # scénarios Gherkin, téléphone
npm run test:appareils           # système + scénarios sur Pixel 7 (Android) et iPhone 14 (moteur de Safari)
npm run test:docker              # système + acceptation contre l'image Linux et PostgreSQL
```

| Niveau | Outil | Nombre | Portée |
|---|---|---|---|
| Unitaire et fonctionnel (back) | pytest | voir `npm run test:backend` | Prix, validation, API, base, transactions, cache, administration, défenses HTTP |
| Unitaire (front) | Jasmine / Karma | 100 | Géométrie, supports, lecture de fichiers, visionneuse, panier, pages, administration |
| Système | Playwright | 14 × 4 profils | Navigateur + API + base : ordinateur, mobile, Pixel 7, iPhone 14 |
| Acceptation | Cucumber (Gherkin, français) | 51 scénarios × 4 profils | Parcours client et gérant : ordinateur, mobile, Pixel 7, iPhone 14 |

Rapports dans `reports/` : couverture (`couverture-backend/`, `couverture-front/`), système
(`systeme/`), acceptation (`acceptation.html`).

`test:docker` demande Docker démarré. Il construit l'image, lance le site et PostgreSQL dans une
pile isolée (`atelier3d-test`, mots de passe jetables), joue les tests puis détruit la pile.

Les tests de bout en bout tournent par défaut sur une base SQLite jetable. Pour les jouer sur
un PostgreSQL existant : `E2E_DATABASE_URL=postgresql+psycopg://…`.

Le profil iPhone utilise WebKit, le moteur de Safari (`npx playwright install webkit`). C'est une
bonne approximation d'iOS, pas un vrai appareil : le redémarrage hors connexion n'y est pas
vérifiable (le moteur de test plante) et reste à contrôler sur un vrai iPhone.

Navigateur des tests : Edge par défaut ; `PW_CHANNEL=chrome` pour Chrome ; `PW_CHANNEL=chromium`
pour le Chromium fourni avec Playwright (`npx playwright install chromium`).

## Qualité et sécurité, en local

```
backend/.venv/Scripts/python -m ruff check backend --config backend/ruff.toml   # analyse statique (dont règles de sécurité)
backend/.venv/Scripts/python -m pip_audit -r backend/requirements.txt           # failles des dépendances Python
npm audit ; npm --prefix frontend audit                                         # failles des dépendances Node
```

## Chaîne CI/CD (GitHub Actions)

Décrite dans [`.github/workflows/ci.yml`](../.github/workflows/ci.yml). Elle tourne à chaque envoi
sur `main`, à chaque demande de fusion et à chaque étiquette `v*`. Rien n'est livré si une étape échoue.

| Étape | Jobs | Bloquant si |
|---|---|---|
| Qualité | analyse statique (ruff), compilation du front, licences des sources (ScanCode), licences des dépendances | erreur d'analyse ou de compilation, licence à réciprocité forte (GPL, AGPL…) |
| Tests | backend (pytest), front (Karma) | un test échoue ou la couverture passe sous 100 % |
| Sécurité | failles des dépendances (pip-audit, npm audit), analyse du code (Semgrep), secrets oubliés (Gitleaks) | faille connue, motif dangereux, secret dans l'historique Git |
| Image | construction, démarrage d'essai, failles (Trivy) | l'image ne démarre pas, ou faille critique corrigeable |
| E2E | tests système et scénarios Gherkin sur PostgreSQL 16, ordinateur et mobile | un test ou un scénario échoue |
| Livraison | publication de l'image, déploiement (manuel) | — |

L'image est publiée dans le registre de conteneurs GitHub (`ghcr.io/<compte>/<dépôt>`) :
`:<commit>` et `:latest` pour la branche principale, `:<étiquette>` pour chaque étiquette `v*`.

Les rapports (couverture, ScanCode, licences, Trivy, e2e) sont joints à chaque exécution, dans
l'onglet **Actions** du dépôt.

### Déploiement

Le déploiement est **manuel** : onglet *Actions* → *CI/CD* → *Run workflow* → cocher
« Déployer ». Il ne fait rien tant que ces secrets ne sont pas définis dans
*Settings > Environments > production* :

| Secret | Contenu |
|---|---|
| `DEPLOY_HOST`, `DEPLOY_USER` | Serveur de production et compte SSH |
| `DEPLOY_SSH_KEY` | Clé privée SSH |
| `DEPLOY_PATH` | Dossier du serveur contenant `docker-compose.yml` et `.env` |

Le job se connecte au serveur, récupère l'image qui vient d'être publiée et relance le site
(`docker compose pull web && docker compose up -d`). Sur le serveur, `.env` contient
`POSTGRES_PASSWORD`, `ADMIN_PASSWORD_HASH` et, derrière un proxy HTTPS, `ALLOWED_HOSTS` et
`TRUST_PROXY=1` (relayé par `docker-compose.yml` ; avec le proxy Caddy, `docker-compose.https.yml` le pose déjà). Ajoutez des approbateurs à
l'environnement « production » pour qu'une personne valide chaque mise en production.

### Tickets de cas d'usage

`node ci/creer_tickets.mjs` prépare un ticket par fichier `e2e/features/*.feature` (aperçu dans
`reports/tickets/`). Avec `--envoyer` et les variables `GITHUB_REPOSITORY` et `GITHUB_TOKEN`, il
les crée dans GitHub, sans doublon.

## Où régler quoi

- Tarifs, matières, qualités, couleurs, produits : écran `/admin` (stockés en base).
- Valeurs de départ d'une base neuve : `backend/app/db.py` et `backend/app/workshop.py`.
- Imprimante (plateau, vitesse, périmètres, correction de la durée) : valeurs de départ dans
  `backend/app/workshop.py`, puis réglage dans l'onglet « Machine » de l'administration (table `printer_settings`).
- Procédés : `backend/app/workshop.py`.
- Activer la résine ou la découpe laser : `enabled=True` dans `workshop.py`, une fois le
  moteur de prix correspondant écrit.
- Fichiers d'exemple : `node e2e/tools/make-example.mjs`.


## Mettre à jour le moteur de tranchage

1. Sur https://github.com/prusa3d/PrusaSlicer/releases, choisir la version et l'AppImage Linux x64.
2. Télécharger le fichier, calculer son empreinte (`sha256sum`) et la comparer à celle publiée.
3. Renseigner `PRUSASLICER_URL` et `PRUSASLICER_SHA256` (variables du dépôt GitHub pour la CI, `.env`
   pour une construction locale), puis `docker compose --profile tranchage build tranchage`.
4. Lancer le service et `python slicer/check_reference.py http://127.0.0.1:8200` : les écarts avec
   `slicer/reference.json` disent ce que la nouvelle version change aux durées et aux poids.
5. Si le changement est voulu : `--record`, relire `slicer/reference.json`, versionner. Sinon, garder
   l'ancienne version. La version du moteur fait partie de l'empreinte du cache : les pièces seront
   retranchées avec la nouvelle.

Tests sans le vrai moteur : `npm run test:slicer` (faux PrusaSlicer, `slicer/tests/faux_trancheur.py`).
