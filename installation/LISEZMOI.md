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
(mot de passe de 12 caractères minimum ; rien ne s'affiche pendant la frappe, c'est normal). Il fait
le reste et affiche l'adresse du site :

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
| Sauvegarder vos données | Dans ce dossier : `docker compose exec -T db pg_dump -U atelier3d atelier3d > sauvegarde.sql` |
| Sauvegarder les fichiers des clients | Les fichiers 3D envoyés avec les commandes sont dans le volume `fichiers`. Dans ce dossier : `docker compose cp web:/data/fichiers ./sauvegarde-fichiers` (à faire en même temps que la base). |

Le site redémarre tout seul avec l'ordinateur, tant que Docker se lance au démarrage.

## Ouvrir le site à vos clients

Tel qu'installé, le site ne répond que sur l'ordinateur où il tourne : c'est voulu, pour que vous
puissiez l'essayer sans risque. Pour le rendre accessible sur Internet, il faut un nom de domaine
et un proxy HTTPS devant lui (Caddy, Traefik, nginx ou l'offre de votre hébergeur), puis ajouter
deux lignes au fichier `.env` de ce dossier et relancer `docker compose up -d` :

```
ALLOWED_HOSTS=votre-domaine.fr
TRUST_PROXY=1
```

Ne publiez jamais le site sans HTTPS : le mot de passe d'administration circulerait en clair.

## À savoir

- Le fichier `.env` créé par l'installation contient vos mots de passe (celui de l'administration
  sous forme d'empreinte, illisible). **Ne le partagez pas.**
- Le paiement en ligne n'est pas encore branché : une commande est enregistrée « en attente de
  paiement ».
- Les tarifs et les produits fournis sont des exemples : remplacez-les depuis l'administration.

## Paiement en ligne et e-mails (facultatif)

Ajoutez ces lignes au fichier `.env` de ce dossier, puis relancez `docker compose up -d` :

- **E-mails aux clients** : `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, et
  `PUBLIC_URL` (l'adresse de votre site, pour les liens de suivi).
- **Paiement par carte (Stripe)** : `STRIPE_SECRET_KEY` et `STRIPE_WEBHOOK_SECRET`, pris dans votre
  compte Stripe ; déclarez chez Stripe l'adresse `https://VOTRE-DOMAINE/api/payments/webhook`.
  Commencez par les clés de test et une commande d'essai.

Sans ces lignes, le site fonctionne : pas d'e-mail, et les commandes se règlent hors ligne.
TVA, frais d'envoi et coordonnées pour les factures se règlent dans l'administration, onglet **Vente**.
