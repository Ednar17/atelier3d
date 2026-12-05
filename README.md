# Atelier 3D

Un site pour vendre de l'impression 3D en ligne :

- **Devis immédiat** — le client dépose son fichier 3D (STL, STEP, 3MF ou OBJ), le tourne, voit les
  supports nécessaires et obtient son prix tout de suite.
- **Boutique** — des objets déjà au catalogue, à commander dans la couleur de son choix.
- **Administration** — vous réglez vous-même vos tarifs, votre machine, vos matières, vos couleurs
  et vos produits, et vous consultez les commandes reçues.

Le site fonctionne sur ordinateur et sur téléphone, où il peut s'installer comme une application.

> **Ce projet se reprend avec Claude, sans rien réexpliquer.**
> Il a été construit avec Claude, et tout ce qui a été fait, décidé et laissé de côté est consigné
> dans le dépôt. Ouvrez ce dossier dans Claude Code et écrivez : *« Lis `docs/PASSATION.md` et
> dis-moi où en est le projet. »* Vous reprenez exactement là où le travail s'est arrêté.
> Le détail est à la [section 5](#5-reprendre-le-projet-avec-claude).

> **À savoir avant de l'ouvrir au public.** Le paiement en ligne (Stripe) ne s'active qu'avec vos clés
> dans le fichier `.env` ; sans elles, une commande reste « en attente de paiement » et vous la passez
> vous-même à « payée » (la facture est alors émise). Une **pièce sur mesure** n'est payable en ligne
> que si le service de tranchage (`SLICER_URL`) a vérifié son prix ; sans lui, vous confirmez le prix
> avec le client et le règlement se fait hors ligne (les produits du catalogue restent payables). Les tarifs et
> produits fournis sont des **exemples** : remplacez-les par les vôtres depuis l'administration.

---

## 1. Installer le site

Il vous faut un seul logiciel : [Docker Desktop](https://www.docker.com/products/docker-desktop/)
(installez-le, ouvrez-le, attendez qu'il soit démarré).

Ensuite, ouvrez le dossier **`installation`** et lancez le script :

| Système | Ce que vous faites |
|---|---|
| **Windows** | Clic droit sur `installer.ps1` → **Exécuter avec PowerShell** |
| **Linux, macOS** | Dans un terminal ouvert dans ce dossier : `sh installer.sh` |

Le script vous demande **l'identifiant et le mot de passe** que vous voulez pour
l'administration (mot de passe de 12 caractères minimum), puis il télécharge le logiciel, crée la
base de données, démarre le site et affiche son adresse : **http://localhost:8000**.

Rien n'est à compiler. Votre mot de passe n'est écrit nulle part : seule son empreinte est
conservée. Pour mettre à jour le site ou changer ce mot de passe, relancez simplement le script.
Le détail (arrêt, sauvegarde, ouverture sur Internet) est dans
[installation/LISEZMOI.md](installation/LISEZMOI.md).

> Le dossier `installation` se suffit à lui-même : vous pouvez le copier seul sur un autre
> ordinateur ou un serveur. Il est aussi joint, sous forme d'archive, à chaque version publiée
> du projet.

---

## 2. Utiliser l'administration

Allez sur **http://localhost:8000/admin** (lien « Administration » en bas de chaque page) et
entrez votre identifiant et votre mot de passe. La session se ferme seule au bout de 8 heures.

**Si le site vous a été livré déjà installé**, des identifiants de départ vous ont été remis par
la personne qui l'a installé. Un bandeau vous rappelle alors de les remplacer : ouvrez l'onglet
**Compte**, choisissez votre identifiant et un mot de passe de 12 caractères ou plus, confirmez
avec le mot de passe actuel. Faites-le avant d'ouvrir le site au public.

| Onglet | Ce que vous pouvez faire |
|---|---|
| **Tarifs** | Prix de l'heure machine, frais de préparation, retrait des supports, prix minimum par pièce, pertes de matière, remises par quantité. |
| **Machine** | Écart toléré entre l'estimation et le prix ferme du tranchage (au-delà : « prix à confirmer »). Taille du plateau (elle limite aussi les pièces acceptées), largeur d'extrusion, périmètres, vitesse moyenne, temps perdu par couche, chauffe, densité des supports, et **correction de la durée** : si vos impressions durent 20 % de plus que l'estimation, mettez 1,2. |
| **Vente** | Délai de fabrication affiché aux clients (jours ouvrés, plus un jour par tranche d'heures d'impression). Livraison (retrait gratuit et/ou envoi : forfait, tranches de poids, envoi offert dès un montant), TVA (franchise en base ou taux, prix saisis TTC), coordonnées du vendeur pour les factures, état du paiement en ligne. |
| **Vitrine** | Vos réalisations (photos, légende, matière, ordre ; sans photo la rubrique est masquée), « Qui sommes-nous » et coordonnées, textes des mentions légales, CGV et politique de confidentialité (pages « à compléter » tant qu'ils sont vides). |
| **Produits** | Ajouter un objet à la boutique, changer son prix ou sa description, le retirer de la vente (case « En vente ») ou le supprimer. |
| **Matières** | Prix au kilo, densité, vitesse d'impression relative, description et fiche conseil (usages, résistance, chaleur, aspect) affichées au client. |
| **Qualités** | Les hauteurs de couche proposées (rapide, standard, fin…). |
| **Couleurs** | Les teintes proposées. |
| **Commandes** | Les 100 dernières commandes, filtrables par état. Si le service de tranchage est en place : prix ferme de chaque pièce, G-code à imprimer, alerte « prix à confirmer ». Faire avancer une commande en un clic (payée, en impression, expédiée avec numéro de suivi facultatif ou prête à retirer, terminée, annulée) : le client reçoit un e-mail à chaque étape si l'envoi d'e-mails est configuré. Note interne, historique, lien de la page de suivi du client. Détail, total, e-mail du client pour le recontacter, **téléchargement du fichier 3D** de chaque pièce sur mesure (ou « Fichier à demander au client » s'il n'a pas pu être envoyé) ; suppression d'une commande, de ses coordonnées et de ses fichiers. |
| **Mise en ligne** | Ce qui reste à régler avant d'ouvrir au public (identifiants, HTTPS, pages légales, coordonnées du vendeur, données d'exemple, sauvegarde récente, e-mails, paiement), vérifié sur l'état réel du site, et la date de la dernière sauvegarde. |
| **Compte** | Changer votre identifiant et votre mot de passe. Mot de passe oublié : relancez le script d'installation. |

Trois choses à retenir :

1. **Cliquez sur « Enregistrer »** après une modification : rien n'est appliqué avant.
2. **Les prix se saisissent en euros** (`12,50` ou `12.50`), les remises et les pertes en pourcentage.
3. **Un changement est visible tout de suite** dans votre navigateur, et **au plus une minute
   plus tard** pour les visiteurs déjà sur le site.

Vous ne pouvez pas casser le site par une faute de frappe : une valeur incohérente (prix négatif,
remise de 150 %…) est refusée avec un message, et l'ancienne valeur reste en place.

### Comment le prix d'une pièce sur mesure est calculé

```
prix d'une pièce = matière + temps machine + retrait des supports   (au moins le prix minimum)
total            = prix d'une pièce × quantité, moins la remise, plus les frais de préparation
```

- **matière** : poids estimé de la pièce (avec ses pertes) × prix au kilo de la matière choisie ;
- **temps machine** : durée d'impression estimée × prix de l'heure machine.

Le prix est toujours calculé par le serveur : un client ne peut pas le modifier.

---

## 3. Essayer le parcours d'un client

Deux fichiers d'essai sont fournis dans le dossier `example` : `potence.stl` et `equerre.step`.

1. Sur la page d'accueil, cliquez sur **Déposer un fichier** et choisissez l'un d'eux.
2. Tournez la pièce, ou cliquez sur **Orientation automatique**.
3. Les zones en surplomb apparaissent en rouge sur la pièce, ce qui dépasse du plateau en rouge vif.
   **Comparer des orientations** propose la moins chère, la plus solide et la plus belle, chacune avec
   son prix ; **Repérer les parois fines**, **Mesurer** et le curseur **Aperçu des couches** aident à
   examiner la pièce.
4. Choisissez matière, qualité, couleur, remplissage et quantité : le prix se met à jour.
5. **Ajouter au panier**, puis **Valider la commande** : un numéro de commande s'affiche.
6. Retrouvez la commande dans l'onglet **Commandes** de l'administration.

---

## 4. Ce qui n'est pas encore fait

| Sujet | État |
|---|---|
| Paiement en ligne | Non branché. Il faudra un prestataire de paiement et un compte à votre nom. |
| Vérification des pièces sur mesure | Le prix repose sur des mesures faites dans le navigateur du client. Chaque commande concernée est marquée « Mesures à vérifier » : contrôlez le fichier avant de fabriquer. |
| Suivi des commandes | L'administration affiche les commandes et l'e-mail du client ; elle ne permet pas encore de changer leur état ni d'envoyer des e-mails : vous écrivez au client depuis votre messagerie. |
| Impression résine et découpe laser | Annoncées « bientôt » sur le site, pas encore chiffrées. |
| Comptes clients | Aucun. La seule donnée personnelle collectée est l'e-mail (et le nom, facultatif) laissé à la commande. |
| Mentions légales, CGV, politique de confidentialité | À rédiger et à ajouter par vos soins : elles sont obligatoires pour vendre en ligne, et le site collecte un e-mail. |

---

## 5. Reprendre le projet avec Claude

Ce site a été réalisé au fil d'une longue conversation avec Claude, l'assistant d'Anthropic. Cette
conversation ne vous est pas transmise telle quelle, mais **son contenu utile l'est** : c'est ce
qu'on appelle ici la passation. Vous pouvez donc continuer le projet avec votre propre Claude,
comme si vous aviez suivi tout le travail.

### Ce qui vous est transmis

| Fichier | À quoi il sert |
|---|---|
| `CLAUDE.md` | Les règles du projet. Claude le lit **tout seul** dès qu'il ouvre le dossier. |
| `docs/PASSATION.md` | Le journal de bord : ce qui existe, pourquoi c'est fait ainsi, ce qui a été vérifié, les pièges rencontrés, ce qui reste à faire. |

### Comment faire, en trois gestes

1. Installez **Claude Code** (application de bureau) et ouvrez-y **le dossier du projet**.
2. Écrivez :

   > Lis `docs/PASSATION.md` puis dis-moi où en est le projet.

3. Demandez ensuite ce que vous voulez, avec vos mots. Par exemple :
   « branche le paiement en ligne », « ajoute le suivi des commandes », « change les couleurs du site ».

Vous n'avez rien à expliquer du passé : Claude le lit dans ces deux fichiers.

### Pour que la passation reste utile

À la fin d'une séance de travail, demandez simplement : *« Mets à jour `docs/PASSATION.md` »*.
La personne suivante, ou vous-même dans six mois, repartira ainsi du bon endroit.

---

## 6. Pour les développeurs

| Document | Contenu |
|---|---|
| [installation/LISEZMOI.md](installation/LISEZMOI.md) | Installation chez le client, mise à jour, sauvegarde, ouverture sur Internet. |
| [docs/DEVELOPPEMENT.md](docs/DEVELOPPEMENT.md) | Travailler sur le code : installation sans Docker, tests, chaîne CI/CD, déploiement. |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Architecture, sécurité, choix d'optimisation, cible cloud. |
| [docs/REVUE.md](docs/REVUE.md) | Revue avant mise en service : défauts corrigés, ce qui est vérifié, ce qu'il reste à faire avant d'ouvrir au public. |
| [docs/PASSATION.md](docs/PASSATION.md) | Historique du projet, décisions, état exact, suites à donner. |
| `e2e/features/` | Les cas d'usage, écrits en français (Gherkin) et rejoués automatiquement. |
