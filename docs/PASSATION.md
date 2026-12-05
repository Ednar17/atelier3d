# Passation — Atelier 3D

Document de reprise pour une nouvelle session (humaine ou Claude). Il dit ce qui existe, pourquoi
c'est fait ainsi, ce qui a été vérifié, et ce qui reste. État au 30 novembre 2026.

## 1. La demande d'origine

Un site où un client dépose un fichier STL ou STEP, le positionne, génère des supports et obtient
une estimation de prix ; une page boutique pour acheter des objets déjà répertoriés ; d'abord
l'impression FDM, plus tard la découpe laser et la résine. Exigences ajoutées en cours de route :

- tests unitaires, fonctionnels, système et d'acceptation ; scénarios client en **Gherkin** ;
- pile imposée : **FastAPI**, **Angular**, **PostgreSQL** ;
- sécurité, surtout sur les achats ; design attirant, propre au métier ;
- utilisable sur mobile ; architecture cloud ;
- réglages modifiables par le gérant lui-même (tarifs, catalogue) ;
- requêtes sobres (facturation à l'usage) et transactions qui annulent une opération ratée ;
- couverture de code maximale ; chaîne CI/CD (dont ScanCode et pytest), finalement sur GitHub Actions.

## 2. Ce qui existe

| Partie | Où | Rôle |
|---|---|---|
| API | `backend/app/main.py` | Routes publiques, sondes, service du front compilé |
| Prix | `backend/app/pricing.py` | Fonctions pures, centimes entiers |
| Machine | `backend/app/workshop.py` (valeurs de départ), table `printer_settings` | Plateau, vitesses, correction de la durée ; réglés dans l'onglet « Machine » |
| Commandes | `backend/app/orders.py` | Chiffrage et enregistrement ; le serveur seul fixe les montants |
| Catalogue en mémoire | `backend/app/catalog.py` | Copie du catalogue et des tarifs, relue au plus une fois par minute |
| Administration | `backend/app/admin.py`, `admin_auth.py`, `admin_password.py` | API protégée, session par cookie signé, outil de création de l'empreinte |
| Fichiers des clients | `backend/app/files.py` | Fichiers 3D reçus à la commande : nom tiré par le serveur, dossier privé |
| Suivi et e-mails | `backend/app/tracking.py`, `mailer.py` | États, transitions, historique, page de suivi, e-mails SMTP |
| Vente | `backend/app/shop.py`, `payments.py`, table `shop_settings` | Livraison, TVA, facture, paiement en ligne |
| Tranchage | `slicer/` (service, image), `backend/app/slicing.py` | Prix ferme par PrusaSlicer, file en tâche de fond, cache |
| Vitrine | `backend/app/vitrine.py`, tables `site_content`, `gallery_photos` | Réalisations, délais, textes de l'atelier, pages légales, référencement |
| Défenses HTTP | `backend/app/security.py` | CSP, en-têtes, taille des requêtes, limite de débit, origine |
| Schéma | `backend/app/models.py`, `db.py` | Tables et données de départ |
| Moteur géométrique | `frontend/src/app/core/geometry.ts` | Volume, surplombs, supports, orientation automatique (fonctions pures) |
| Visionneuse | `frontend/src/app/core/viewer.ts` | three.js, rendu à la demande |
| Lecture de fichiers | `frontend/src/app/core/loaders.ts`, `frontend/public/occt/step-worker.js` | STL en direct, STEP dans un web worker isolé |
| Pages | `frontend/src/app/pages/` | Devis (`home`), boutique, administration |
| Tests de bout en bout | `e2e/` | Scénarios Gherkin (`features/`), étapes (`steps/`), tests système (`system/`) |
| Installation client | `installation/` | Scripts Windows et Linux : une question, puis le site tourne (image publiée, rien à compiler) |
| CI/CD | `.github/workflows/ci.yml`, `ci/check_licences.py`, `ci/creer_tickets.mjs` | 13 jobs : qualité, tests, sécurité, image, e2e, livraison |

## 3. Décisions à ne pas défaire sans raison

1. **Le navigateur n'envoie jamais de prix.** Les schémas d'entrée refusent tout champ inconnu
   (`extra="forbid"`). Tout montant est recalculé par le serveur. Des tests le vérifient à
   chaque niveau.
2. **Le devis se fait entièrement dans le navigateur ; le fichier 3D ne part qu'à la commande.**
   Aucun calcul serveur sur le fichier : c'est ce qui rend le site peu coûteux. Une fois la commande
   enregistrée, le navigateur envoie le fichier d'origine de chaque ligne « impression »
   (`PUT /api/orders/{id}/files/{n}`, corps brut) avec un jeton remis par `POST /api/orders` (seule
   son empreinte est en base, valable une heure, fermé quand tout est reçu). Le fichier est rangé
   sous un nom tiré par le serveur dans `UPLOAD_DIR` (volume `fichiers` sous Docker), n'est servi
   par aucune route publique, se télécharge depuis l'onglet « Commandes » et s'efface avec la
   commande. Un envoi raté ne défait pas la commande : le client et le gérant le voient (« fichier à
   demander au client »). Les mesures restent déclarées par le navigateur : chaque ligne
   « impression » est toujours `verified = false` (la re-mesure serveur est un autre chantier).
3. **Aucun style ni script en ligne.** Les composants Angular n'ont pas de styles propres (tout
   est dans `frontend/src/styles.css`) pour tenir une CSP sans `unsafe-inline`.
4. **Le lecteur STEP est confiné dans un web worker** servi avec sa propre CSP, parce que la
   bibliothèque OpenCascade génère du code à l'exécution (`unsafe-eval`).
5. **Une transaction par requête, validée avant de répondre.** `POST /api/orders` appelle
   `session.commit()` avant de renvoyer le numéro : un enregistrement raté ne peut pas être
   annoncé comme réussi. Toute erreur annule l'ensemble.
6. **Catalogue en cache 60 s** (`CATALOG_TTL_SECONDS`), vidé à chaque écriture de
   l'administration. Avec plusieurs instances, les autres instances mettent jusqu'à 60 s à voir
   une modification : c'est assumé et documenté.
7. **Compte administrateur.** Identifiants de départ dans la configuration (`ADMIN_USERNAME`,
   `ADMIN_PASSWORD_HASH` : une empreinte scrypt, jamais le mot de passe). L'administrateur les
   remplace depuis l'onglet « Compte » (mot de passe actuel exigé) ; ils passent alors en base
   (table `admin_account`) et la configuration ne sert plus. Tant que ce n'est pas fait, le compte
   est dit « provisoire » et l'écran le rappelle. Relancer le script d'installation avec un
   nouveau mot de passe vide cette table : c'est la procédure « mot de passe oublié ».
   Session : jeton signé dans un cookie `HttpOnly`, `SameSite=Strict`, limité à `/api/admin` ;
   changer le mot de passe invalide toutes les sessions. Sans empreinte, `/api/admin/*` répond 404.
8b. **Coordonnées du client.** Une commande exige un e-mail (nom facultatif), seule donnée
   personnelle collectée. Il n'est visible que de l'administrateur, n'est jamais stocké dans le
   navigateur, et disparaît avec la commande quand l'administrateur la supprime.
8. **`/healthz` ne touche pas la base** (sonde périodique gratuite) ; `/readyz` la vérifie.
9. **Couverture exigée à 100 %**, lignes et branches, des deux côtés. Un test qui manque fait
   échouer `npm test` et la CI.

## 4. Ce qui a été vérifié

État au 27 novembre 2026, commit « Panier : le total disparaît dès que le panier change ».

**Sur GitHub Actions (Linux, PostgreSQL 16), exécution n° 10 : tout est vert.**

| Job | Résultat |
|---|---|
| Analyse statique (ruff), compilation du front | passent |
| Licences des sources (ScanCode) et des dépendances | aucune licence refusée |
| Tests backend (pytest) et front (Karma) | passent, couverture 100 % des deux côtés |
| Failles des dépendances, analyse du code (Semgrep), secrets (Gitleaks) | rien à signaler |
| Image Docker : construction, démarrage d'essai, failles (Trivy) | passe |
| Tests système et scénarios Gherkin sur ordinateur, mobile, Pixel 7 et iPhone 14 (moteur de Safari) | passent |
| Publication de l'image | faite : `ghcr.io/ednar17/atelier3d` (`latest` et empreinte du commit) |

**En local :** installation par le script depuis un dossier vierge (Windows, et Linux en conteneur),
en mode automatisé ; instance Docker locale mise à niveau depuis une ancienne base sans perte.

**Non vérifié :** le script d'installation en mode interactif (questions au clavier) ; le
redémarrage hors connexion sur iPhone (le moteur de test plante) ; de vrais téléphones ; un
déploiement sur un serveur réel ; le job de déploiement, qui n'a pas de cible ; le job « version »,
qui ne se déclenche que sur une étiquette `v…`.

**À savoir :** le dépôt étant privé, l'image publiée l'est aussi. Pour que le script d'installation
la télécharge chez le client, il faut soit rendre le paquet public (réglages du paquet sur GitHub),
soit que le client se connecte au registre (`docker login ghcr.io`) avec un compte autorisé.

## 4 bis. Contrôle des pièces déposées (30 novembre 2026, branche `controle-pieces-deposees`)

Ajouté à la demande du client, dont la première question a été « as-tu testé d'ajouter un fichier 3D ? » :

- **Formats 3MF et OBJ**, en plus de STL et STEP (`loaders.ts`, lecteurs fournis par three.js).
  Un fichier à plusieurs pièces est fusionné, chaque pièce à sa position.
- **Unité du fichier** (millimètres, centimètres, pouces) : STL et OBJ ne la précisent pas. Le choix
  repart en millimètres à chaque nouveau fichier. L'unité inscrite dans un 3MF n'est pas lue.
- **Avertissements, jamais bloquants** (`warnings` dans `home.component.ts`) : maillage non fermé
  (`openEdges` dans `geometry.ts`), parois très fines, pièce minuscule (unité douteuse).
  Le refus d'une pièce plus grande que le plateau existait déjà.
- **Limite assumée** : l'épaisseur des parois est une moyenne (2 × volume ÷ surface), pas une mesure
  locale ; une pièce massive avec une seule zone fine n'est pas signalée. La fermeture du maillage
  n'est pas contrôlée au-delà d'un million de triangles (le message le dit).
- **Non vérifié** : un 3MF sorti d'un vrai trancheur (seul un 3MF minimal fabriqué pour le test a été
  lu) ; les scénarios Gherkin du 3MF (testé au niveau unitaire seulement) ; la CI sur cette branche.

## 4 ter. Prix réglable par le gérant (30 novembre 2026, même branche)

- **Réglages de la machine en base** (table `printer_settings`, une ligne, id = 1), sur le modèle des
  tarifs : valeurs de `workshop.PRINTER` copiées au premier démarrage, `PUT /api/admin/printer` à
  bornes vérifiées par le serveur (`PrinterIn` dans `admin.py`), cache du catalogue vidé à l'écriture.
  Une base existante reçoit la table au démarrage (`create_all`) puis les valeurs de départ (`init_db`).
  Onglet « Machine » de l'administration.
- **Correction de la durée** (`time_factor`, 1,0 par défaut, de 0,5 à 3) : multiplie la durée
  estimée entière (extrusion, couches, chauffe) dans `estimate_fdm`, donc le prix machine ; la matière
  ne change pas. Pas de trancheur branché : c'est un calage manuel sur des impressions chronométrées.
- **Plateau réglable** : `/api/config` renvoie le plateau réglé, et le serveur refuse au chiffrage
  (422, `field` = `geometry.height`, `volume` ou `supportVolume`) une pièce qui ne tient pas sur la
  machine du moment (`_fits` dans `orders.py`). Le schéma `Geometry` ne garde que des bornes larges
  (`MAX_BED` = 1 000 mm), puisque le plateau n'est plus connu à l'import du module.
- Le catalogue en mémoire fait désormais 6 lectures (machine en plus) à chaque rechargement.
- **Non vérifié** : la CI sur cette branche ; un calage réel avec des impressions chronométrées.

## 4 quater. Envoi du fichier à l'atelier (30 novembre 2026, même branche)

- Voir la décision n° 2. Le panier garde les fichiers **en mémoire** (`CartService.files`) : jamais
  dans le stockage du navigateur. Après un rechargement, la ligne affiche « Fichier non joint » et la
  commande passe quand même ; l'administration indique alors « Fichier à demander au client ».
- Envois l'un après l'autre après la commande ; chaque ligne affiche « envoyé », « n'a pas pu être
  envoyé » ou « non joint » dans la confirmation, la commande restant affichée comme enregistrée.
- Taille : `UPLOAD_MAX_MB` (100 par défaut). La limite générale de 64 Ko (`BodyLimitMiddleware`)
  reste en place partout ailleurs ; seule la route d'envoi a la sienne (+ 64 Ko de marge), et le
  flux est aussi mesuré à l'écriture. Débit : `UPLOAD_LIMIT_PER_MINUTE` (30).
- Le contenu n'est pas contrôlé (seule l'extension : stl, stp, step, 3mf, obj) : il est servi en
  `application/octet-stream`, `attachment`, `nosniff`, au seul administrateur.
- La CSP n'a pas changé (`connect-src 'self'` couvre l'envoi).
- **Non vérifié** : un fichier proche de 100 Mo (seuls de petits fichiers sont testés) ; l'image
  Docker avec le volume `fichiers` (`npm run test:docker` non lancé) ; la CI sur cette branche.

## 4 quinquies. Suivi des commandes (1er décembre 2026, même branche)

- **États** (`tracking.py`) : en attente de paiement → payée → en impression → expédiée ou prête à
  retirer → terminée ; annulée possible jusqu'à l'impression. Transitions vérifiées par le serveur
  (409 sinon), chaque état horodaté dans la table `order_events` (créée seule sur une base existante ;
  colonnes `tracking_token`, `note`, `tracking_number` ajoutées par `upgrade_schema`, jetons de suivi
  attribués aux anciennes commandes au démarrage). Le gérant passe lui-même une commande à « payée ».
- **Administration**, onglet Commandes : boutons d'état, filtre par état, numéro de suivi facultatif à
  l'expédition, note interne, historique avec le sort de chaque e-mail, lien de suivi du client.
- **Page de suivi** `/suivi/<jeton>` (`GET /api/track/{jeton}`, limite `TRACK_LIMIT_PER_MINUTE`) : jeton
  aléatoire de 32 caractères propre à la commande ; ni e-mail, ni nom, ni note, ni numéro complet. Le
  jeton est stocké en clair (il sert à recomposer le lien des e-mails) : c'est une clé de lecture seule.
- **E-mails** (`mailer.py`) : texte brut, SMTP réglé par `SMTP_*` dans `.env` ; sans hôte ni expéditeur,
  désactivés et signalés dans l'onglet Commandes. Envoyés en tâche de fond APRÈS la validation en base ;
  résultat noté sur l'événement (`sent`, `failed`, `disabled`), échec journalisé. Objet = texte fixe +
  numéro court ; `EmailMessage` refuse tout retour à la ligne dans un en-tête.
- **Non vérifié** : l'envoi réel d'un e-mail (aucun serveur SMTP ici ; SMTP simulé dans les tests) ;
  la CI sur cette branche.

## 4 sexies. Livraison, TVA, facture, paiement (1er décembre 2026, même branche)

Les choix appartiennent au client : tout est réglable (onglet « Vente » de l'administration, `.env`),
les valeurs de départ sont des **exemples** (`shop.DEFAULTS`).

- **Livraison** : retrait (gratuit) ou envoi, chacun activable. Envoi : tranches de poids (première
  tranche qui couvre le poids estimé), forfait au-delà ou sans tranche, gratuité dès un montant
  d'articles. Poids estimé : grammes calculés pour les impressions, poids réglable par produit
  (`products.weight_grams`, 100 g par défaut). Frais calculés par le serveur (`shipping_fee`).
  Adresse demandée pour un envoi seulement, jamais gardée dans le navigateur, visible du seul
  gérant et sur la facture, effacée avec la commande.
- **TVA** : franchise en base (mention « TVA non applicable, art. 293 B du CGI ») ou taux. Prix saisis
  TTC. Calcul sur le total de la commande, envoi compris : HT = TTC ÷ (1 + taux) arrondi au centime
  le plus proche (moitié vers le haut), TVA = TTC − HT (testé : HT + TVA = TTC toujours). Régime et
  montant figés sur la commande. Un seul taux pour toute la boutique.
- **Facture** : numéro continu (`shop_settings.invoice_next`) attribué au passage à « payée », dans la
  même transaction, ligne verrouillée (`with_for_update`) : une transaction annulée rend son numéro,
  pas de trou. Coordonnées du vendeur figées sur la commande. Page `/facture/<jeton de suivi>`
  imprimable (feuille d'impression dans `styles.css`), accessible au client et au gérant. La facture
  montre le nom et l'adresse de livraison du client, jamais son e-mail.
- **Paiement** : `PaymentProvider` (`payments.py`), Stripe Checkout appelé en HTTP (aucune dépendance
  ajoutée). Montant = total enregistré. Passage à « payée » uniquement sur webhook signé
  (`Stripe-Signature`, HMAC-SHA256, âge ≤ 5 min), idempotent (une commande déjà payée ne bouge plus),
  montant vérifié. Sans `STRIPE_SECRET_KEY` + `STRIPE_WEBHOOK_SECRET`, désactivé : paiement hors ligne.
  `PAYMENT_PROVIDER=simulation` : prestataire factice pour les tests de bout en bout seulement (avertit
  au démarrage). **CSP inchangée** : partir vers la page hébergée est une navigation, que la CSP ne
  restreint pas, et aucun script tiers n'est chargé.
- **Non vérifié** : **aucun paiement réel** (ni Stripe en mode test : aucune clé, aucun compte, appels
  simulés) ; l'impression d'une facture sur papier ; la conformité juridique des factures (à faire
  valider par le comptable du client) ; la CI sur cette branche.

## 4 septies. Prix ferme par tranchage (1er décembre 2026, même branche)

Voir `docs/ARCHITECTURE.md` (« Moteur de tranchage ») pour le contrat, le choix de PrusaSlicer et sa
licence. Résumé de ce qui est livré :

- **Service** `slicer/service.py` (bibliothèque standard seule) : `GET /version`, `POST /slice` ;
  config PrusaSlicer générée des réglages ; limites de durée / mémoire / processeur, dossier temporaire
  effacé, parallélisme borné. Image `slicer/Dockerfile` en deux étapes, AppImage téléchargée et vérifiée
  par SHA-256 (adresse et empreinte à fournir : aucune n'est inventée), utilisateur non privilégié.
  Compose : service `tranchage` sous le profil `tranchage`, sans port publié, `read_only`, 2 Go, 2 CPU.
- **Site** (`slicing.py`) : file en tâche de fond après l'envoi du fichier, reprise au démarrage des
  lignes en attente, cache `slice_cache`, prix ferme (`pricing.firm_fdm`, mêmes règles que l'estimation,
  correction de durée comprise), `verified` vrai, « prix à confirmer » au-delà du seuil (onglet
  Machine, 15 % par défaut), G-code téléchargeable par le gérant, effacé avec la dernière commande qui
  s'en sert. Orientation et échelle du client envoyées avec la pièce (`transform`).
- **Tests** : moteur simulé (unitaires, fonctionnels) ; service HTTP réel + faux PrusaSlicer
  (`npm run test:slicer`, et le scénario Gherkin `11-tranchage.feature`) ; job CI
  `tranchage-reference` avec le vrai moteur et les pièces de `example/` (`slicer/reference.json`), sauté avec un avertissement tant que les variables
  `PRUSASLICER_URL` et `PRUSASLICER_SHA256` du dépôt ne sont pas renseignées.
- **Vrai moteur, vérifié en CI le 1er décembre 2026** : PrusaSlicer 2.8.1, AppImage « older-distros »
  (variables du dépôt `PRUSASLICER_URL` / `PRUSASLICER_SHA256`, empreinte vérifiée par `sha256sum -c`).
  Elle se construit sur `debian:bookworm-slim` ; elle exige **WebKitGTK 4.0** (`libwebkit2gtk-4.0-37`,
  pas la 4.1). Image : 330 Mo. Tranchage : potence 0,5 s, équerre 0,3 s ; valeurs enregistrées dans
  `slicer/reference.json`, le job `tranchage-reference` est bloquant. Aucun profil d'imprimante de
  PrusaSlicer n'est utilisé : la configuration est écrite par `config_ini` et la 2.8.1 l'a acceptée.
- **Non vérifié, à faire** : correspondance de l'orientation (angles d'Euler X, Y, Z de three.js) avec
  `--rotate-x/-y/--rotate` de PrusaSlicer ; mémoire au plus fort d'un tranchage (seule la mémoire au
  repos, 11 Mo, est visible en CI) ; `npm run test:docker` non lancé ; démarrage du service à la demande : non fait (le service
  au repos est un simple processus Python).

## 4 octies. Vitrine et confiance (1er décembre 2026, même branche)

Rien n'est inventé sur l'atelier : tout vient de l'administration (onglet **Vitrine**, et délais dans
l'onglet **Vente**, fiches dans **Matières**).

- **Réalisations** : photos envoyées par le gérant seul (`POST /api/admin/gallery`, corps = image), type
  reconnu au contenu (JPEG, PNG, WebP ; SVG refusé), 2 Mo au plus : **refusées** au-delà, pas
  redimensionnées (le faire demanderait une bibliothèque d'images, non ajoutée). Texte alternatif
  obligatoire. Servies sous `/medias/<clé>` avec cache d'un an (`immutable`), chargement différé.
  Galerie vide : rubrique masquée. Aucune photo d'exemple.
- **Délais** : délai de base en jours ouvrés + un jour par tranche d'heures d'impression estimées
  (`vitrine.lead_days`), affiché sur le devis, le panier (« estimation ») et dans l'e-mail de confirmation.
- **Conseils** : fiche par matière (usages, résistance, chaleur, aspect), modifiable ; valeurs de départ
  = propriétés générales des matières, pour une base neuve seulement. Aides « Qu'est-ce que… » (balises
  `details`, utilisables au clavier) pour qualité, remplissage, supports.
- **Atelier** : « Qui sommes-nous » et coordonnées sur l'accueil (masqués si vides). Pages
  `/mentions-legales`, `/cgv`, `/confidentialite` : texte du gérant, sinon gabarit des rubriques marqué
  « à compléter » (jamais de texte juridique). Liens en pied de page et près du champ e-mail.
- **Référencement** : titre et description par page (données des routes), Open Graph (statique dans
  `index.html`, puis mis à jour par `SeoService`), données structurées LocalBusiness (si raison sociale)
  et ItemList/Product (boutique) en bloc `application/ld+json` ajouté par le script (jamais exécuté :
  la CSP n'a pas changé), `robots.txt` et `sitemap.xml` générés par le serveur ; suivi, facture et
  administration en `noindex` et exclus de `robots.txt`.
- **Poids de l'accueil** (compilation de production, avant → après l'axe) : chargement initial
  354,57 → 362,54 ko bruts (96,41 → 98,45 ko transférés, +2 %) ; module de la page de devis
  588,18 → 592,50 ko bruts (129,22 → 130,51 ko transférés).
- **Non vérifié** : contrastes mesurés avec un outil (les couleurs n'ont pas changé, sauf l'orange
  existant pour les alertes) ; rendu des balises Open Graph par un vrai réseau social ; indexation réelle ;
  la CI sur cette branche. **À fournir par le client** : photos de ses réalisations, textes légaux
  (mentions, CGV, confidentialité), présentation et coordonnées.

## 4 nonies. Préparation de la mise en ligne (1er décembre 2026, même branche)

Aucun déploiement, achat ni compte : l'hébergeur et le domaine sont des choix du client.

- **HTTPS** : `installation/docker-compose.https.yml` + `Caddyfile` (Caddy 2.8.4, certificat obtenu et
  renouvelé seul, HTTP → HTTPS). Activé par le fichier `.env` (`DOMAIN`, `COMPOSE_FILE=…:docker-compose.https.yml`,
  écrits par le script d'installation si un domaine est donné). Le site y reçoit `ALLOWED_HOSTS`,
  `TRUST_PROXY=1`, `PUBLIC_URL` ; HSTS et cookies `Secure` suivent (déjà conditionnés à une requête
  arrivée en HTTPS par un proxy déclaré) ; le site n'est plus publié sur l'hôte (`ports: !reset`,
  Compose ≥ 2.24). `CADDY_TLS=internal` : certificat local pour les tests. Sans domaine : inchangé.
- **Sauvegardes** : conteneur `sauvegarde` (image PostgreSQL), `installation/sauvegarde.sh` : chaque nuit
  `pg_dump` + archive du volume `fichiers` (fichiers clients, G-code, photos), écrite d'abord en `.tmp`
  puis renommée (jamais à moitié), rotation 7 quotidiennes / 4 hebdomadaires (`BACKUP_KEEP_*`), dossier
  `BACKUP_DIR` (`./sauvegardes`). Résultat noté dans la table `backup_status` (créée par le site),
  affiché dans l'onglet **Mise en ligne**. Restauration : `installation/restaurer.sh` (`--oui` exigé).
- **Exploitation** : `healthcheck` Compose du site sur `/readyz` (la base aussi), `/healthz` reste celui
  de l'image ; redémarrage automatique ; journaux bornés (10 Mo × 3) ; limites de mémoire ; site, proxy
  et sauvegarde en lecture seule, utilisateurs non privilégiés pour le site et le proxy. Exceptions :
  PostgreSQL (écrit dans plusieurs dossiers système) et le conteneur de sauvegarde (root sans capacités
  ajoutées, pour écrire dans le dossier de l'hôte), documentées dans les fichiers.
- **Liste de contrôle** (`backend/app/checklist.py`, onglet « Mise en ligne ») : identifiants, HTTPS,
  pages légales, coordonnées du vendeur, données d'exemple, sauvegarde de moins de 36 h, e-mail,
  paiement Stripe — calculés à chaque affichage, rien à cocher.
- **Migrations** : Alembic **pas nécessaire à ce jour**. Tous les axes n'ont fait qu'ajouter des
  tables (créées par `create_all`), des colonnes à valeur par défaut et des index (rejoués par
  `upgrade_schema`, testé sur une base ancienne). Passer à Alembic dès qu'il faudra renommer, changer un
  type ou supprimer une colonne.
- **Déploiement CI** : job `deploiement` laissé sans cible ; secrets `DEPLOY_HOST`, `DEPLOY_USER`,
  `DEPLOY_SSH_KEY`, `DEPLOY_PATH` décrits dans `docs/DEVELOPPEMENT.md`.
- **Tests** : liste de contrôle (pytest, Karma, Gherkin `13-mise-en-ligne.feature`) ; rotation des
  sauvegardes vérifiée à la main sur un dossier de test ; `e2e/tools/test-exploitation.mjs` (proxy avec
  certificat local, redirection, HSTS, ports non publiés, sauvegarde réelle puis restauration), branché
  sur `npm run test:docker`.
- **Non vérifié** (moteur Docker arrêté sur ce poste) : `npm run test:docker` et donc le test
  d'exploitation, le proxy, la sauvegarde et la restauration réelles ; **un vrai certificat et un vrai
  serveur ne peuvent pas l'être ici** ; les scripts d'installation en mode interactif (syntaxe contrôlée
  seulement) ; la CI sur cette branche.

## 4 undecies. Revue d'attaque et deux failles corrigées (2 décembre 2026)

Revue du code du point de vue d'un attaquant (lecture seule). Deux failles importantes, corrigées :

- **Payer une pièce au prix qu'on a soi-même déclaré.** Le prix d'une pièce sur mesure vient des mesures
  (volume, surface) envoyées par le navigateur, donc falsifiables. Correction (`payment_hold` dans
  `orders.py`) : **quand le tranchage est actif**, le paiement en ligne n'est ouvert qu'une fois chaque
  pièce tranchée par le serveur, et jamais si la commande est « prix à confirmer » (le gérant recontacte
  le client). Refus : 409 avec la raison ; la page de suivi l'affiche (`payNote`). **Sans tranchage**, le
  risque reste : ne jamais imprimer sans vérifier le fichier.
- **Remplir le disque avec des commandes jamais payées** (et occuper le moteur de tranchage).
  Corrections : quota de fichiers par commande (`ORDER_UPLOAD_MAX_MB`, 300 Mo) ; envoi refusé (507)
  quand il reste moins de `MIN_FREE_DISK_MB` (2 Go) libres ; **purge** des commandes impayées de plus
  de `UNPAID_RETENTION_DAYS` jours (30), avec leurs fichiers et G-code, au démarrage puis au plus une
  fois par heure (à la prise de commande). Purge seulement si le paiement en ligne est actif (sans lui,
  une commande « en attente » attend un règlement hors ligne) et jamais pour une commande annotée par
  le gérant.
- **Restent ouverts** (moins graves) : e-mails de confirmation envoyables à n'importe quelle adresse
  (environ 10 par minute et par IP : harcèlement possible, réputation du serveur d'envoi) ; connexion
  admin limitée par IP seulement (pas de blocage global ni de double authentification) ; tranchage
  lancé avant paiement (borné par le quota par commande, mais une file d'attente plafonnée serait
  mieux) ; attaques massives par saturation réseau : à parer chez l'hébergeur (pare-feu, CDN).
- **Tests** : `backend/tests/functional/test_protections.py`, test Karma de la page de suivi.
  Scénarios Gherkin non relancés en local (machine ménagée) : laissés à la CI.

## 4 duodecies. Quatre failles graves fermées (4 décembre 2026, branche `equipe-agents-decembre`)

Suite de l'audit de l'itération 0. Tests d'abord (un commit rouge puis un commit de correction par règle).

- **Prix ferme avant tout paiement en ligne, trancheur ou pas** (`payment_hold`, `orders.py`). Remplace
  le « Sans tranchage, le risque reste » de la section 4 undecies : sans trancheur, une commande avec une
  pièce sur mesure n'est plus payable en ligne (409 « L'atelier doit confirmer le prix… », règlement hors
  ligne) ; les produits du catalogue seuls le restent. Nouveau point « tranchage » de la liste de mise en
  ligne. Test « deux pièces, une seule tranchée » : détecte le défaut volontaire `any` au lieu de `all`.
- **X-Forwarded-For** : uvicorn le croyait (image : `--forwarded-allow-ips='*'` ; local : 127.0.0.1 par
  défaut) et réécrivait l'adresse du client, donc toutes les limites tombaient. Désormais `--no-proxy-headers`
  partout (Dockerfile, `run-server.mjs`, `server.mjs`), l'image ne pose plus `TRUST_PROXY=1` ; avec
  `TRUST_PROXY=1` l'application lit seule la dernière adresse et le protocole (`security.py`). Garde-fou :
  `tests/unit/test_lancement.py` relit chaque commande de lancement (depuis le 4/12 : retrouvée par
  `git ls-files`, voir 4 terdecies). **Piège** : un déploiement derrière un répartiteur doit poser `TRUST_PROXY=1` lui-même.
- **Purge** : jamais une commande avec `payment_ref` (page de paiement ouverte ; échéance de 21 jours depuis, 4 terdecies). **settle** : argent reçu pour
  une commande introuvable, annulée ou payée par une autre session → `log.error` avec référence et montant.
  À faire : une alerte « paiement à rembourser » visible du gérant dans l'administration.
- **Quota par commande** : un envoi à la fois par commande (`KeyedLock`, `files.py`), test déterministe.
  Non couvert : réserve de disque sous envois simultanés de commandes différentes ; plusieurs instances.
- **Non vérifié** : image Docker réelle, scénarios Gherkin et Playwright (pas de navigateur). Pas de scénario
  Gherkin pour « pièce sur mesure non payable sans trancheur » : le serveur e2e tourne avec un trancheur.

## 4 terdecies. Échéance de la purge, double encaissement, lancement à la main (4 décembre 2026, même branche)

Suite de l'audit de l'itération 1 (`audit-code-2`, M1 à M3) et de la revue rapide. Tests d'abord.

- **Purge (S1)** : une page de paiement ouverte protège la commande 21 jours, 35 depuis (4 quattuordecies) (`PAYMENT_HOLD_SECONDS`,
  `orders.py`) : session Stripe de 24 h au plus + paiements différés (SEPA, virement) confirmés jusqu'à deux
  à trois semaines plus tard. Colonne `orders.payment_open_since` (heure d'ouverture, via `ADDED_COLUMNS`) ;
  à la mise à niveau, une commande en attente déjà ouverte est protégée à partir de la mise à niveau. La purge
  recontrôle chaque commande au moment d'effacer (`still_purgeable` : UPDATE conditionnel qui prend le verrou
  de la ligne). Un paiement arrivé après l'échéance reste journalisé « à rembourser ».
- **Double encaissement (S2)** : le paiement en ligne appliqué garde sa référence dans `orders.payment_online_ref`
  (colonne via `ADDED_COLUMNS`) ; un rejeu n'est muet que si cette référence est celle de la notification.
  Commande marquée « payée » à la main page ouverte après la mise à niveau, puis paiement en ligne : « à rembourser ».
  Avant la mise à niveau (colonne vide, même référence, `payment_open_since` = 0) : « à vérifier » depuis le
  4/12 (rejeu ou deuxième encaissement, indiscernables en base ; jamais un encaissement muet).
- **Lancement (S3)** : `python -m app [--host] [--port]` depuis `backend/` (`app/__main__.py`), toujours
  `proxy_headers=False`. Le garde-fou `test_lancement.py` retrouve dans les fichiers suivis (`git ls-files`) toute
  commande `uvicorn …` dont les arguments commencent par une option ou une cible et contiennent une cible
  `module:objet` (options avant ou après), les tableaux d'arguments uvicorn des scripts Node, et tout appel
  appel Python aux fonctions `run` et `Config` d’uvicorn qui ne passe pas `proxy_headers=False` ; il interprète les commandes par
  uvicorn. Non vus : gunicorn, hypercorn, `docker run -e`, `env_file:`, un `Dockerfile.*` (revue Fable 2, n° 2) ; il lit TRUST_PROXY dans le Dockerfile (ENV/ARG, continuations,
  forme ancienne) et les fichiers compose (`${…:-…}`) comme Docker. **Piège** : `docker-compose.https.yml`
  est le seul fichier où TRUST_PROXY=1 est attendu ; la lecture des compose est un motif, pas un analyseur YAML.
- **Journal (S4)** : échec de connexion admin « depuis <client> (par le proxy <proxy>) » avec TRUST_PROXY=1
  (`client_address`, `security.py`, partagée avec le limiteur).
- **Docs (S5)** : README, LISEZMOI, REVUE, DEVELOPPEMENT ; point « tranchage » renommé (« rien d'encaissé en
  ligne sans prix vérifié ») et « Sans objet » en paiement hors ligne.
- **S6** : jeton admin arrondi à la seconde supérieure (`admin_auth.py`), test à horloge fixée.
- **Non fait** : bouton « Payer » encore proposé par le front quand le paiement est retenu (409 affiché) ;
  alerte « à rembourser » dans l'administration ; cookie `Secure` quand TRUST_PROXY est oublié derrière HTTPS ;
  `event.order_id` absent dans settle (TypeError, revue n° 7). **Non vérifié** : image Docker, Caddy, front.

## 4 quattuordecies. Contenu des fichiers, e-mails, sessions admin, suites (4 décembre 2026, même branche)

Itération 3 de l'équipe (règles T1 à T4 de Leslie, audit `audit-code-1` n° 4 et 5). Tests d'abord, un couple
de commits par règle.

- **T1 — contenu des fichiers** (`files.py`, `ContentCheck`, appelé dans `FileStore.save`) : contrôlé au fil de
  la réception (4 Ko de début gardés, jamais le fichier entier) ; refus 422 avec la raison, rien sur le disque :
  fichier vide ; exécutable ou archive sous .obj, .step, .stp et .stl (sous .stl même complété à une taille
  cohérente : G1 de l'audit 4) ; .3mf qui ne commence pas par une entête zip ; .stl ni binaire (voir U3 en
  section 4 quindecies : taille 84 + 50 × k, k ≥ 1, compteur non exigé) ni texte (« solid » après BOM et
  blancs, sans octet nul) ; STEP sans « ISO-10303-21 » ; octet nul dans un format texte. Dans le doute,
  accepté (un STL binaire qui commence par « solid » passe s'il est cohérent). **Hors règle** : la géométrie.
- **T2 — e-mails** : `ORDER_EMAIL_LIMIT_PER_HOUR` (5) confirmations par heure et par boîte (`mailbox`,
  `security.py` : casse, « +étiquette », points Gmail) → 429 ; `MAIL_LIMIT_PER_HOUR` (100) e-mails par heure
  au total (`notify(..., budget)`, `tracking.py`) → commande acceptée ; depuis U2 (section 4 quindecies), confirmation « pending », jamais perdue.
  Le nom d'une pièce à imprimer n'est plus recopié (« Pièce sur mesure ») ; le nom du client ne l'était pas.
  **Piège** : compteurs en mémoire, une instance (comme les autres limites).
- **T3 — sessions admin** (`admin_auth.AdminSessions`) : clé HMAC = secret aléatoire du processus, lié à
  l'empreinte (changer le mot de passe ferme tout) ; la déconnexion révoque le jeton (gardé jusqu'à son
  expiration). **Coût** : un redémarrage déconnecte le gérant ; plusieurs instances = affinité nécessaire.
- **T4** : protection contre la purge portée à 35 jours (source Stripe citée dans `orders.py`) ; rejeu d'une
  commande payée avant la mise à niveau (`payment_online_ref` vide, même référence, `payment_open_since` = 0)
  journalisé « à vérifier » ; commande purgée pendant l'ouverture du paiement → 409 (plus de 500).
- **À proposer** : compteur global d'échecs de connexion admin (voir `rendu-dev-3.md`).
- **Non vérifié** : front (message des 422 et 429 à l'écran), image Docker, vrai SMTP.

## 4 quindecies. Envois simultanés, plafond d'e-mails, STL au compteur faux (4 décembre 2026, même branche)

Itération 4 de l'équipe (règles U1 à U4 de Leslie). Tests d'abord, un couple de commits par règle.

- **U1 — envois simultanés** (`main.py`, `upload_file`, `upload_room`, `record_upload`, `waiting_line`).
  **Cause** (reproduite par `test_envois_simultanes.py`, sortie rouge : « QueuePool limit of size 5 overflow 10
  reached ») : chaque envoi gardait sa session, donc une connexion du réservoir, pendant toute la réception ;
  la route étant `async`, la base était interrogée sur la boucle. Au 16e envoi simultané (SQLite fichier :
  5 + 10 connexions), l'attente d'une connexion bloquait la boucle, donc tout le site, 30 s, puis 500 ; les
  envois bloqués ne finissaient jamais (fichiers partiels). Ce n'était pas un verrou SQLite. **Correction** :
  deux sessions courtes, hors boucle (`run_in_threadpool`) : avant la réception (droits, ligne, reste du
  quota), après (ligne relue, enregistrement) ; aucune connexion tenue pendant la réception. Réservoir épuisé
  ou base verrouillée → 503 « réessayez » + Retry-After, fichier effacé. Quota R4 : toujours le verrou par
  commande (un processus). **PostgreSQL** (lecture du code, non essayé) : réservoir 5 + 5, donc le même
  blocage dès le 11e envoi avant correction ; après, idem SQLite (connexion rendue pendant la réception).
- **U2 — plafond d'e-mails** (`tracking.py` : `notify`, `release_held` ; `main.py` : `schedule_mail(capped)`,
  `release_mail`, tâche de fond « e-mails-en-attente » toutes les 60 s lancée au démarrage). Le plafond
  `MAIL_LIMIT_PER_HOUR` ne vise plus que la confirmation de commande ; le gérant et le paiement reçu passent
  toujours. La confirmation est « pending » en base dès la commande (même transaction, si l'envoi est actif),
  puis « sent », envoyée dans l'ordre des événements après chaque confirmation et toutes les 60 s (reprise
  après redémarrage). Erreur SMTP : reste « pending », plafond non consommé, relevé arrêté (ordre tenu),
  nouvel essai au relevé suivant ; envoi coupé : rien ne bouge. Commande qui a changé d'état entre-temps
  (payée, annulée…) : « skipped », pas envoyée (choix : l'e-mail du nouvel état fait foi). Un seul relevé à
  la fois, verrou pris sans attente : aucun fil n'attend un envoi SMTP. **Reste** : e-mail parti puis arrêt
  avant la validation de « sent » → renvoyé une fois (au moins une fois, jamais perdu) ; le plafond est en
  mémoire (repart à zéro au redémarrage).
  `ORDER_LIMIT_PER_HOUR` (20 par adresse IP) : une adresse ne prend que 20 % du plafond. La limite par boîte
  (`ORDER_EMAIL_LIMIT_PER_HOUR`) ne joue que si l'envoi d'e-mails est actif. **Pièges** : sans `PUBLIC_URL`,
  une confirmation retenue part avec le lien de l'hôte de la dernière requête (relatif avant toute requête
  après un redémarrage) : régler `PUBLIC_URL` en production (m1 de l'audit 5, non corrigé) ; front : l'état « pending » n'a pas de libellé dédié (hors périmètre).
- **U3 — STL binaire** (`files.py`, `ContentCheck.finish`) : accepté si taille ≥ 134, (taille − 84) multiple
  de 50 et au moins un octet nul, quel que soit le compteur de triangles. Un texte quelconque n'a pas d'octet
  nul : refusé même à une taille cohérente. **Hypothèse** : un vrai STL binaire contient toujours un octet nul
  (attributs à 0, coordonnées nulles) ; un STL sans aucun serait refusé à tort.
- **U4** : T1 ci-dessus corrigée (.stl cité avec les autres formats).
- **Non vérifié** : PostgreSQL, image Docker, serveur réel (uvicorn) sous 24 envois de 3 Mo, vrai SMTP.

## 4 sexdecies. File d'e-mails jamais bloquée, STL en UTF-16, « skipped » (4 décembre 2026, même branche)

Itération 5 de l'équipe (règles V1 à V3 de Leslie). Remplace, pour les erreurs SMTP, ce que dit U2 ci-dessus
(« relevé arrêté, ordre tenu ») : ce n'est plus vrai.

- **V1 — un e-mail qui échoue ne bloque jamais les suivants** (`tracking.py`, `release_held`, `_definitive`).
  Défaut corrigé (G2 de l'audit 5) : une adresse refusée par le serveur restait « pending » en tête de file et
  arrêtait chaque relevé, à vie. Désormais le relevé passe à la confirmation suivante après tout échec, sans
  consommer le plafond. Refus définitif (code 5xx, destinataire refusé en 5xx) → « failed » (visible du
  gérant), plus d'essai. Erreur passagère (connexion, 4xx, tout autre échec) → reste « pending », nouvel
  essai au relevé suivant ; « failed » au 20e essai (`MAIL_RETRIES`) ou si l'événement a plus de 24 h
  (`MAIL_RETRY_AGE`). **Pièges** : les essais sont comptés en mémoire (remis à zéro au redémarrage ; la
  borne de 24 h, elle, part de l'événement en base) ; un relevé a lieu toutes les 60 s et après chaque
  commande : sous un fort trafic, 20 essais peuvent passer en moins de 20 minutes ; l'ordre d'envoi n'est
  plus strict quand une confirmation échoue (les suivantes partent avant elle) ; SMTP injoignable : chaque
  relevé essaie toutes les confirmations en attente (délai de 15 s par étape, dans le fil de fond).
- **V2 — STL** (`files.py`, `_utf16_text`) : un fichier dont le début (4 Ko) se lit comme du texte UTF-16
  (petit ou grand boutiste, avec ou sans BOM : caractères imprimables, retours à la ligne, tabulations) n'est
  pas un STL binaire. Un vrai STL binaire donne des caractères de contrôle (compteur de triangles, zéros).
- **V3 — « skipped » au premier relevé, plafond atteint** : pas un défaut. Une confirmation passe « skipped »
  seulement si la commande a changé d'état (payée, annulée) ; ce contrôle précède celui du plafond, car ne
  rien envoyer ne consomme rien. Preuve par essai : plafond de 2, 4 commandes, la 3e annulée → « skipped » au
  relevé suivant, la 4e reste « pending ».
- **Non vérifié** : vrai SMTP (codes réels), PostgreSQL, serveur réel.
- **Reprise V1/V2 (revue Fable 5), remplace le premier point ci-dessus** : seul un destinataire refusé en 5xx
  (`SMTPRecipientsRefused`) passe « failed ». Panne du serveur (connexion, délai, authentification 535,
  expéditeur refusé, HELO, déconnexion, 421…) : relevé arrêté et journalisé, tout reste « pending », aucun
  essai compté, plafond intact (`_server_down`). Autre échec propre à une confirmation (450, message refusé…) :
  nouvel essai pas avant 5 min (`MAIL_RETRY_SPACING`), « failed » au 20e ou après 24 h. Élément illisible
  (exception dans `compose` ou `event.order`) : « failed » journalisé, la file continue. V2 : tout blanc
  Unicode (espace insécable, espace fine, saut de page) compte comme texte. **Piège** : le test
  `test_les_confirmations_en_attente_partent_seules` échoue parfois (client0 envoyé deux fois, environ 1 fois
  sur 4 seul, déjà avant cette reprise, essai fait sur 5d3372b) : cause non recherchée.

## 4 octodecies. Cookie Secure par PUBLIC_URL, commandes facturées protégées (4 décembre 2026, même branche)

Itération 7, décisions de Sami (« Oui, les deux »).

- **X1** : `PUBLIC_URL` en `https://` → cookie de session admin « Secure » quelle que soit la requête, même sans
  `TRUST_PROXY` (`admin.open_session`). Sinon inchangé. Si `PUBLIC_URL` est en https sans `TRUST_PROXY=1` : point
  « https » de la liste de mise en ligne en échec (« proxy non déclaré ») et avertissement au démarrage
  (`main.create_app`). **Contrepartie** : avec une adresse publique en https, une connexion admin en http simple ne
  garde pas de session. Les tests relisent la session avec `client.base_url = "https://testserver"`.
- **X2** : une commande avec numéro de facture ne se supprime pas. Voies de suppression trouvées : route
  `DELETE /api/admin/orders/{id}` (qui sert aussi à l'effacement des données d'un client) → 409 « Commande
  facturée : … sans trou. Vous pouvez l'annuler. », rien effacé ; purge des impayées (`orders._purgeable`) →
  `invoice_number IS NULL` exigé (garde-fou : une facture n'est posée qu'au passage à « payée »). Aucune autre
  suppression de commande dans `backend/app` (la suppression du catalogue ne touche pas les commandes).
  Annuler une commande facturée reste possible et garde la facture.
- **Non fait** : facture d'avoir ; sort d'une demande d'effacement d'un client facturé (anonymisation) ; front (le message du 409 n'a pas été vu dans l'interface).

## 4 septdecies. File d'attente des confirmations retirée (4 décembre 2026, même branche)

Itération 6 (règle W1, décision de Leslie). **Remplace U2 (4 quindecies) et toute la section 4 sexdecies pour
les e-mails** : la file a produit un défaut grave à chaque version (adresse refusée en tête, file vidée par une
panne, G3 adresse non ASCII sans SMTPUTF8 qui bloque tout, M4 double envoi). Ne pas la remettre.

- **Un e-mail part tout de suite ou il est abandonné, jamais remis à plus tard** (`tracking.notify`, tâche de
  fond après la validation). Plafond global atteint → confirmation « failed », avertissement au journal
  (« plafond global … non envoyée »). Envoi refusé ou en erreur (toute exception : adresse refusée, non ASCII,
  panne, 554…) → « failed » pour cet e-mail seul, erreur au journal ; rien d'autre n'est touché.
- **Retirés** : `release_held`, `_refused`, `_server_down`, `_attempts`, `MAIL_RETRIES`, `MAIL_RETRY_SPACING`,
  `MAIL_RETRY_AGE`, le fil « e-mails-en-attente » (relevé de 60 s), `app.state.release_mail`, l'état « pending »
  écrit avec la commande, l'état « skipped ». Le test instable a disparu avec la file.
- **Gardés** : gérant et paiement hors plafond, 20 commandes/h par IP, 5 confirmations/h par boîte (seulement
  si les e-mails sont actifs), plafond de 100/h (`MAIL_LIMIT_PER_HOUR`), aucun texte libre d'un inconnu.
- **M4** : `notify` ne fait rien si l'événement a déjà un état noté ; une confirmation ne part jamais deux fois.
- **Bases existantes** : aucune colonne n'avait été ajoutée pour la file (`email_status` existait déjà). Des
  événements restés « pending » ou « skipped » le restent : plus rien ne les lit ni ne les envoie. Le tableau
  de bord du gérant les affiche « e-mail en cours » (libellé par défaut de `mailState`, front non modifié).
- **Reprise (revue Fable 6)** : toute exception, composition du message comprise, donne « failed » journalisé ;
  le plafond ne compte que les envois partis : une panne SMTP ne le consomme pas. Le paiement en ligne reçu hors
  plafond est testé.
- **Y1 (itération 8, remplace l'ancien `full` puis `allow`)** : jamais plus de `MAIL_LIMIT_PER_HOUR`
  confirmations sur une heure glissante, en série comme en simultané. `RateLimiter.reserve` prend la place sous
  le verrou AVANT l'envoi ; `release` la rend si l'e-mail n'est pas parti (composition, SMTP, base) ; le verrou
  n'est pas tenu pendant l'envoi. Un e-mail parti garde sa place même si la base échoue ensuite. Avant : 12
  partaient pour 3 en simultané, et 5 pour 3 « en série » avec le vrai serveur (la réponse part avant la tâche
  d'envoi : des envois lents se chevauchent). Tests : `test_plafond_global.py` (fils réels, faux SMTP retenu).
- **Pièges** : une confirmation refusée par le plafond est perdue (choix assumé) ; un arrêt du serveur entre la réponse et
  la tâche de fond, ou un échec de `session.commit()` après un envoi réussi, laisse l'état vide (« e-mail en
  cours ») : l'e-mail est parti ou non, sans renvoi, seul le journal le dit. Non vérifié : vrai SMTP, PostgreSQL.

## 4 decies. La pièce en 3D (1er décembre 2026, même branche, axe 9)

Tout se passe dans le navigateur (`core/geometry.ts`, `core/viewer.ts`, page de devis) ; les prix
viennent toujours du serveur.

- **Marques par face** (`MARK` dans `viewer.ts`) : surplomb (orange-rouge), hors du volume (rouge),
  paroi fine (violet). Les surplombs sont peints même supports désactivés (avant : masqués).
- **Volume de la machine** : `Viewer.setBed` redessine le plateau quand le catalogue (réglages
  « Machine ») arrive ou change ; `outsideBed` repère les faces qui dépassent, `setBedAlert` rougit le cadre.
- **Comparer des orientations** : `orientationChoices` cherche parmi les 26 directions de
  `autoOrient` la moins chère (= orientation automatique), la plus solide (la moins haute : une pièce
  FDM casse entre deux couches) et la plus belle (le moins de surface en surplomb) ; doublons retirés.
  Chacune est chiffrée par `api/quotes/print` (géométrie seulement) ; hors plateau : pas de demande.
- **Parois fines** : `thickness` lance un rayon vers l'intérieur depuis chaque face (Möller–Trumbore,
  coût faces × faces). **Version allégée** : au-delà de 12 millions de tests, une face sur k est
  mesurée (`sampled`, signalé à l'écran). Calcul à la demande, une fois par fichier, mis à l'échelle
  ensuite. Pas de Web Worker : un très gros fichier peut figer la page une à deux secondes.
- **Aperçu des couches** : plan de coupe horizontal (`setClip`, `localClippingEnabled`) sur la pièce
  et les supports. Le vrai tracé PrusaSlicer (G-code) n'est pas affiché : à faire avec l'axe 6.
- **Matière** : brillance déduite de l'identifiant de la matière (`FINISH` dans la page : petg, resine,
  tpu, abs/asa, silk), PLA et autres satinés. Un champ « aspect » dans l'administration serait plus juste.
- **Mesure** : mode exclusif avec « Poser une face » ; deux clics, distance affichée, troisième clic
  pour recommencer ; effacée quand la pièce bouge.
- **Tests** : Karma (géométrie, visionneuse, page), Gherkin `14-piece-3d.feature` (6 scénarios).
- **Poids** : lot initial 98,45 → 98,81 ko transférés.
- **Non vérifié** : vrais téléphones, très gros fichiers, rendu de la brillance à l'œil.

### Scénario mis de côté (1er décembre 2026)

- `10-vente.feature`, « Une commande envoyée garde l'adresse pour le gérant », étiqueté
  `@instable-iphone` : **sauté en CI sur iPhone seulement** (`e2e/tools/acceptation.mjs`), à la demande
  du propriétaire, en attendant d'être revu. Symptôme : sous WebKit Linux, le clic sur « Valider la
  commande » attend 30 s sans aboutir (run 46730276817). Il passe sur ordinateur, mobile et Pixel, et
  reste joué en local (`npm run test:acceptance:iphone`). Piste : le bouton reste désactivé (devis du
  panier recalculé après la saisie de l'adresse, ou adresse non prise en compte par WebKit).

## 5. Pièges rencontrés

- **Node** : Angular 22 exige Node ≥ 22.22. Sur le poste d'origine, Node 18 reste la version par
  défaut ; une copie portable de Node 22 est dans `%LOCALAPPDATA%\Programs\node22\`. `nvm.exe`
  refuse de s'exécuter hors d'un vrai terminal.
- **Docker et `localhost`** : le navigateur peut joindre `localhost` en IPv6. `docker-compose.yml`
  publie donc le port sur `127.0.0.1` **et** `[::1]`.
- **Fichiers à empreinte** : Angular 22 nomme ses fichiers avec des minuscules et des tirets
  (`chunk-JB3-Yvzd.js`). L'expression régulière de cache longue durée
  (`backend/app/security.py`, `_HASHED`) en tient compte.
- **Tests Karma** : lancés par Playwright (`frontend/karma.conf.cjs`), le lanceur Chrome standard
  étant instable sous Windows. Un service qui démarre un minuteur doit être créé **dans** le test
  `fakeAsync`, pas dans `beforeEach`.
- **WebKit sous Linux** : le navigateur de test peut ne jamais finir de se fermer. Les scénarios
  se terminent donc par une sortie forcée (`forceExit` dans `cucumber.mjs`), et les jobs de la CI
  ont une durée maximale.
- **Panneau navigateur intégré de Claude** : le service worker du site y passe en mode dégradé
  (ses requêtes échouent). Ce n'est pas un défaut du site : il est normal dans Chrome.
- **Tests système** : un seul exécutant (`workers: 1`), car ils comptent les commandes en base.
- **Safari** : il ignore l'en-tête de requête `Cache-Control: no-cache`. Pour forcer le rechargement du
  catalogue après une modification, `ApiService.refresh(true)` change l'adresse (`?v=…`).
- **Prix affiché** : `quoting` est un état *calculé* (réglages affichés ≠ réglages du prix reçu), pas un
  drapeau mis à jour après coup ; sinon le bouton d'ajout reste actif un instant sur un prix périmé.
- **Tests 3D en CI** : rendu logiciel, donc lent ; délai Jasmine porté à 30 s (`karma.conf.cjs`).
- **Champs numériques** : un champ vidé ne doit jamais devenir 0 (`toNumber` dans
  `frontend/src/app/core/admin-fields.ts`).
- **Champ numérique et virgule** : le navigateur de test (en anglais) vide un `<input type="number">` qui reçoit « 1,2 » ;
  les tests Karma saisissent donc « 1.2 » dans le champ et testent la virgule en appelant la méthode.
- **Chemins longs sous Windows** : un environnement virtuel Python ne se crée pas dans un dossier
  au chemin très long.

## 6. Ce qui reste à faire, par ordre de priorité

0. **Calage sur la vraie imprimante, avant l'ouverture** : dérouler `docs/FICHE-TEST-ATELIER.md`
   (réglages « Machine » relus par l'imprimeur, quatre pièces imprimées avec le G-code du site, durée
   et poids réels comparés, « Correction de la durée » ajustée). Vérifie aussi le dernier point non
   vérifié du tranchage : l'orientation choisie sur le site est-elle celle que PrusaSlicer imprime ?
0 bis. **Scénario mis de côté sur iPhone** (section « Scénario mis de côté ») : à revoir.
1. ~~Paiement~~ : fait (section 4 sexies), reste à brancher les vraies clés et le webhook chez Stripe.
2. **Re-mesure des fichiers côté serveur** : faite par le tranchage (4 septies) une fois le moteur
   construit. (Texte d'origine :) avant encaissement : envoi du fichier vers un stockage
   objet privé, worker d'analyse, comparaison avec les mesures déclarées, passage de
   `verified` à vrai.
3. **Sauvegarde du dossier des fichiers clients** (volume `fichiers`) : rien ne la planifie.
3 bis. ~~Suivi des commandes~~ : fait (section 4 quinquies). Reste : relance automatique d'un e-mail en échec.
3 ter. (ancien) **Suivi des commandes** dans l'administration : changement d'état, coordonnées du client,
   e-mails. Cela introduit des données personnelles, donc RGPD.
4. **Migrations de schéma** (Alembic) : pas encore nécessaire (section 4 nonies), à introduire au
   premier renommage ou changement de type.
5. **Limite de débit partagée** (Redis ou WAF) dès qu'il y a plusieurs instances.
6. **Résine et découpe laser** : écrire leur moteur de prix, puis `enabled=True` dans `workshop.py`.
7. **Cible de déploiement** : choisir l'hébergeur, renseigner les secrets `DEPLOY_*` (le reste est prêt, section 4 nonies).

## 7. Comment travailler dans ce dépôt

- Lancer `npm test` avant de conclure quoi que ce soit ; `npm run test:docker` avant de livrer.
- Tout nouveau comportement : un test à chaque niveau concerné, et un scénario Gherkin s'il est
  visible par le client ou le gérant.
- Les textes du site, des tests et de la documentation sont en français.
- Ne jamais écrire de secret dans le dépôt : tout passe par `.env` (ignoré par Git) ou les
  secrets du dépôt GitHub.
