# Revue avant mise en service — Atelier 3D

Revue du 27 novembre 2026, faite en vue d'un déploiement par le client. Elle dit ce qui a été
trouvé, ce qui a été corrigé, et ce qui reste à décider ou à faire **avant d'ouvrir le site au public**.

## 1. Verdict

Le site est **installable et utilisable tel quel sur un ordinateur ou un serveur privé**. Il n'est
**pas encore prêt à être exposé sur Internet ni à encaisser** : il manque le HTTPS, le paiement,
et les pages légales. Rien de cela n'est un défaut du code ; ce sont des étapes qui dépendent de
choix du client (hébergeur, prestataire de paiement, textes juridiques).

## 2. Défauts trouvés pendant la revue, et corrigés

| # | Défaut | Gravité | Correction |
|---|---|---|---|
| 1 | Une commande n'enregistrait aucun moyen de joindre le client, alors que le paiement se fait hors ligne. | Bloquant | E-mail obligatoire à la commande (nom facultatif), visible du seul administrateur. |
| 2 | Les dépendances Python fixées au départ comportaient des failles connues (Starlette). | Élevée | Mises à jour ; `pip-audit` bloque désormais la CI à la moindre faille connue. |
| 3 | Derrière un proxy, la limite de débit lisait la première adresse de `X-Forwarded-For`, que le client écrit lui-même : il pouvait contourner la limite, y compris sur la connexion à l'administration. | Élevée | Lecture de la dernière adresse, celle qu'ajoute le proxy. Test dédié. |
| 4 | Sous Safari, après une modification dans l'administration, l'ancien catalogue restait affiché une minute (Safari ignore `Cache-Control: no-cache` en requête). | Moyenne | Rechargement forcé par changement d'adresse. Vérifié sur le moteur de Safari. |
| 5 | Entre la saisie d'un réglage et le recalcul, l'ancien prix restait affiché avec le bouton d'ajout actif. Le montant facturé restait juste, l'affichage non. | Moyenne | L'état « prix périmé » est calculé à l'instant de la saisie. |
| 6 | Dans l'administration, vider un champ de prix le mettait à 0 sans avertissement. | Moyenne | Un champ vide ou illisible garde l'ancienne valeur. |
| 7 | Les fichiers à empreinte d'Angular 22 n'étaient plus reconnus : ils n'étaient pas mis en cache longue durée. | Faible (performance) | Reconnaissance corrigée, test système. |
| 8 | Aucune réponse n'était compressée. | Faible (performance, coût) | Compression gzip au-delà de 1 Ko. |
| 9 | Une base créée par une version antérieure n'aurait pas reçu les nouvelles colonnes. | Bloquant pour une mise à jour | Mise à niveau automatique au démarrage, testée sur une ancienne base. |
| 10 | Aucun moyen d'effacer les données d'un client. | Légale | Suppression d'une commande et de ses coordonnées depuis l'administration. |
| 11 | Le compte administrateur ne pouvait pas être changé sans ligne de commande, et n'avait pas d'identifiant. | Moyenne | Identifiant + onglet « Compte » ; bandeau tant que les identifiants de départ sont en place. |

## 3. Ce qui a été vérifié

| Vérification | Où | Résultat |
|---|---|---|
| Tests unitaires et fonctionnels du backend, couverture 100 % | local et GitHub Actions | passent |
| Tests unitaires du front, couverture 100 % | local et GitHub Actions | passent |
| Tests système et scénarios Gherkin : ordinateur, mobile, Pixel 7, iPhone 14 (moteur de Safari) | local (SQLite) et GitHub Actions (PostgreSQL) | passent |
| Image Docker : construction, démarrage, failles (Trivy) | GitHub Actions | passe |
| Failles des dépendances, analyse du code (Semgrep), secrets (Gitleaks), licences (ScanCode) | GitHub Actions | voir l'onglet Actions du dépôt |
| Installation par le script, depuis un dossier vierge | Windows et Linux (conteneur) | fonctionne, en mode automatisé |

**Non vérifié :** le script d'installation en mode interactif (questions posées au clavier) ; le
redémarrage hors connexion sur iPhone (le moteur de test plante) ; un vrai iPhone et un vrai
téléphone Android ; un déploiement sur un serveur réel ; la tenue en charge.

## 4. À faire avant d'ouvrir au public

Mis à jour le 1er décembre 2026. L'onglet **Mise en ligne** de l'administration vérifie les points
marqués « (vérifié) » sur l'état réel du site.

| # | Sujet | Où en est-on | Qui |
|---|---|---|---|
| 1 | Remplacer les identifiants de départ (vérifié) | Onglet « Compte ». | Client |
| 2 | HTTPS (vérifié) | Prêt : donner le nom de domaine au script d'installation (proxy Caddy, certificat automatique). Reste : choisir l'hébergeur et le domaine, faire pointer le DNS. | Client |
| 3 | Mentions légales, CGV, confidentialité (vérifié) | Pages et liens en place, « à compléter » tant qu'elles sont vides ; textes à rédiger (onglet « Vitrine »). La confidentialité doit mentionner le fichier 3D, l'adresse de livraison et le prestataire de paiement. | Client (avec son conseil) |
| 4 | Coordonnées du vendeur pour les factures (vérifié) | Onglet « Vente » : raison sociale, adresse, SIRET ; modèle de facture à faire valider par un comptable. | Client |
| 5 | Tarifs et produits d'exemple remplacés (vérifié) | Onglets « Tarifs », « Produits », « Vente », « Machine ». | Client |
| 6 | Sauvegardes (vérifié) | Automatiques chaque nuit, restauration documentée. Reste : copier régulièrement le dossier `sauvegardes` hors de la machine. | Client |
| 7 | E-mails (vérifié) | Variables `SMTP_*` et `PUBLIC_URL` dans `.env`. Aucun envoi réel vérifié. | Client |
| 8 | Paiement en ligne (vérifié) | Clés Stripe dans `.env`, webhook à déclarer, paiement de test. Aucun paiement réel vérifié. | Client + développeur |
| 9 | Accès à l'image | Dépôt privé : rendre le paquet public ou connecter le client au registre. | Propriétaire du dépôt |
| 10 | Service de tranchage (requis pour encaisser en ligne une pièce sur mesure) | Sans lui, une pièce sur mesure n'est jamais payable en ligne : l'atelier confirme le prix, règlement hors ligne. Image à construire (version et empreinte de PrusaSlicer), valeurs de référence à enregistrer. | Développeur |
| 11 | Vitrine | Photos de vraies réalisations, présentation, coordonnées, délai de fabrication réaliste. | Client |
| 11 bis | Calage sur la vraie imprimante | Dérouler `docs/FICHE-TEST-ATELIER.md` : quatre pièces imprimées, correction de la durée ajustée, orientation vérifiée. | Client (imprimeur) |
| 12 | Vérification de bout en bout sur le serveur choisi | `npm run test:docker` (dont le test d'exploitation) et un essai réel en HTTPS : jamais lancés sur ce poste. | Développeur |

## 5. Limites connues, acceptables pour un démarrage

- Page de suivi : quiconque possède le lien voit l'état, les lignes et le total d'une commande (jamais
  l'e-mail, le nom ni la note interne). Le lien est aléatoire et personnel ; il est envoyé au client.
- Un e-mail en échec n'est pas renvoyé automatiquement : l'échec est visible dans l'historique.

- Le prix d'une pièce sur mesure repose sur des mesures faites par le navigateur du client : chaque
  commande concernée est marquée « Mesures à vérifier ». Contrôler le fichier avant de fabriquer.
- Un seul compte administrateur, sans double authentification. Une session ouverte ne peut pas
  être fermée à distance, sauf en changeant le mot de passe.
- Limite de débit et cache du catalogue tenus en mémoire : corrects pour une seule instance.
- Évolutions de schéma limitées à l'ajout de colonnes et d'index ; au-delà, introduire Alembic.
- L'administration affiche les commandes mais ne change pas leur état et n'envoie aucun e-mail.
- Supports d'impression estimés pour le prix et l'aperçu : ce n'est pas un tranchage de production.
