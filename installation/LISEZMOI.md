# Installer Atelier 3D

Ce dossier contient tout ce qu'il faut pour installer le site sur un ordinateur ou un serveur.
Rien n'est à compiler : le logiciel est téléchargé déjà prêt.

## Ce qu'il vous faut

Un seul logiciel : **Docker**.

- Windows et macOS : [Docker Desktop](https://www.docker.com/products/docker-desktop/). Installez-le, ouvrez-le et attendez qu'il affiche qu'il est démarré.
- Linux : [Docker Engine](https://docs.docker.com/engine/install/).

## Installer

| Système | Ce que vous faites |
|---|---|
| **Windows** | Clic droit sur `installer.ps1` → **Exécuter avec PowerShell**. |
| **Linux, macOS** | Dans un terminal ouvert dans ce dossier : `sh installer.sh` |

Le script vous demande **l'identifiant et le mot de passe** que vous voulez pour l'administration
(mot de passe de 12 caractères minimum ; rien ne s'affiche pendant la frappe, c'est normal), puis,
**facultativement, votre nom de domaine** (voir « Ouvrir le site à vos clients » ; appuyez sur Entrée
pour l'ignorer). Il fait le reste et affiche l'adresse du site :

- le site : **http://localhost:8000**
- l'administration : **http://localhost:8000/admin**

## Au quotidien

| Vous voulez… | Faites… |
|---|---|
| Mettre à jour le site | Relancez le script d'installation : il télécharge la dernière version et redémarre. Vos réglages et vos commandes sont conservés. |
| Changer vos identifiants | Dans l'administration, onglet **Compte** (il faut le mot de passe actuel). |
| Mot de passe oublié | Relancez le script et répondez `o` à « Le changer ? » : les identifiants que vous y choisissez remplacent les anciens. |
| Arrêter le site | Dans ce dossier : `docker compose down` |
| Le redémarrer | Dans ce dossier : `docker compose up -d` |
| Voir ce qui ne va pas | Dans ce dossier : `docker compose logs web` |
| Sauvegarder | **Automatique** chaque nuit à 3 h : la base, les fichiers des clients et les photos, dans le dossier `sauvegardes` (7 quotidiennes et 4 hebdomadaires gardées). Sauvegarde immédiate : `docker compose exec sauvegarde sh /scripts/sauvegarde.sh maintenant`. La date de la dernière sauvegarde réussie (ou l'erreur) s'affiche dans l'administration, onglet **Mise en ligne**. Copiez régulièrement ce dossier ailleurs (disque externe, stockage en ligne) : une sauvegarde sur la même machine ne protège pas d'une panne de disque. |
| Restaurer une sauvegarde | `docker compose stop web`, puis `docker compose exec sauvegarde sh /scripts/restaurer.sh quotidiennes/AAAA-MM-JJ_HHMM --oui`, puis `docker compose start web`. La base et les fichiers actuels sont remplacés par ceux de la sauvegarde. |

Le site redémarre tout seul avec l'ordinateur, tant que Docker se lance au démarrage.

## Ouvrir le site à vos clients

Tel qu'installé sans nom de domaine, le site ne répond que sur l'ordinateur où il tourne : c'est
voulu, pour que vous puissiez l'essayer sans risque.

Pour l'ouvrir sur Internet :

1. Choisissez un hébergeur (un serveur avec Docker) et un nom de domaine, et faites pointer le
   domaine (enregistrement DNS « A ») vers l'adresse du serveur. Les ports 80 et 443 doivent être ouverts.
2. Relancez le script d'installation et donnez ce nom de domaine quand il le demande.

Le script active alors un proxy (Caddy) qui obtient et renouvelle **seul** le certificat HTTPS,
redirige HTTP vers HTTPS, et le site n'est plus joignable que par lui (ni le site ni la base ne sont
publiés directement). Pour revenir à un site local, relancez le script et répondez `aucun`.

Ne publiez jamais le site sans HTTPS : le mot de passe d'administration circulerait en clair.

## À savoir

- Le fichier `.env` créé par l'installation contient vos mots de passe (celui de l'administration
  sous forme d'empreinte, illisible). **Ne le partagez pas.**
- Avant l'ouverture, l'onglet **Mise en ligne** de l'administration liste ce qui reste à faire
  (identifiants, HTTPS, pages légales, coordonnées du vendeur, données d'exemple, sauvegarde, e-mails,
  paiement), d'après l'état réel du site.
- Les tarifs et les produits fournis sont des exemples : remplacez-les depuis l'administration.

## Paiement en ligne et e-mails (facultatif)

Ajoutez ces lignes au fichier `.env` de ce dossier, puis relancez `docker compose up -d` :

- **E-mails aux clients** : `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, et
  `PUBLIC_URL` (l'adresse de votre site, pour les liens de suivi).
- **Paiement par carte (Stripe)** : `STRIPE_SECRET_KEY` et `STRIPE_WEBHOOK_SECRET`, pris dans votre
  compte Stripe ; déclarez chez Stripe l'adresse `https://VOTRE-DOMAINE/api/payments/webhook`.
  Commencez par les clés de test et une commande d'essai. Une **pièce sur mesure** n'est payable en
  ligne que si le service de tranchage (`SLICER_URL`) a vérifié son prix : sans lui, seuls les produits
  du catalogue se paient en ligne, et vous confirmez le prix des pièces sur mesure avec le client
  (règlement hors ligne). L'onglet **Mise en ligne** le signale.

Sans ces lignes, le site fonctionne : pas d'e-mail, et les commandes se règlent hors ligne.
TVA, frais d'envoi et coordonnées pour les factures se règlent dans l'administration, onglet **Vente**.
