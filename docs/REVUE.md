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

| # | Sujet | Pourquoi c'est nécessaire | Qui |
|---|---|---|---|
| 1 | **Remplacer les identifiants de départ** (onglet « Compte »). | Des identifiants courts ou connus de plusieurs personnes donnent accès aux tarifs et aux coordonnées des clients. | Client |
| 2 | **HTTPS** : nom de domaine et proxy (Caddy, Traefik, nginx ou offre de l'hébergeur), puis `ALLOWED_HOSTS` et `TRUST_PROXY=1`. | Sans HTTPS, le mot de passe d'administration et les e-mails des clients circulent en clair. | Client, avec un développeur |
| 3 | **Mentions légales, CGV, politique de confidentialité** : rédiger les textes dans l'onglet « Vitrine » (pages et liens en place, affichées « à compléter » tant qu'elles sont vides). | Obligatoires pour vendre en ligne ; le site collecte une donnée personnelle et **conserve le fichier 3D envoyé par le client avec sa commande** (la politique doit dire pourquoi, combien de temps, et qu'il est effacé avec la commande). | Client |
| 4 | **Paiement** : créer le compte Stripe, mettre `STRIPE_SECRET_KEY` et `STRIPE_WEBHOOK_SECRET` dans `.env`, déclarer le webhook `https://<domaine>/api/payments/webhook`, faire un paiement de test. | Sans clés, paiement hors ligne seulement. Aucun paiement réel n'a été vérifié pendant le développement. | Client + développeur |
| 4 bis | **Règles de vente** (onglet « Vente ») : régime de TVA, tarifs d'envoi, poids des produits, raison sociale, adresse et SIRET du vendeur. | Les valeurs fournies sont des exemples ; une facture sans coordonnées du vendeur n'est pas valable. Faire valider le modèle de facture par un comptable. | Client |
| 5 | **Remplacer tarifs et produits d'exemple.** | Les valeurs fournies ne correspondent à aucun coût réel. | Client |
| 6 | **Sauvegardes** de la base **et du dossier des fichiers clients** (volume `fichiers`), planifiées. | Les commandes figurent dans `installation/LISEZMOI.md`, mais rien ne les lance automatiquement. | Client |
| 6 bis | **Serveur d'e-mails** : renseigner `SMTP_HOST`, `SMTP_FROM` (et identifiants) et `PUBLIC_URL` dans `.env`. | Sans eux, aucun e-mail ne part (confirmation, changements d'état) ; l'administration le signale. | Client |
| 6 ter | **Service de tranchage** (facultatif) : construire l'image (`PRUSASLICER_URL`, `PRUSASLICER_SHA256`), enregistrer les valeurs de référence, lancer avec `--profile tranchage` et `SLICER_URL`. | Sans lui, le prix reste une estimation (« mesures à vérifier »). Le moteur est sous AGPL : programme séparé, ne pas l'intégrer au site. | Développeur |
| 6 quater | **Vitrine** : photos de vraies réalisations, présentation, coordonnées, délai de fabrication réaliste. | Sans elles les rubriques sont masquées ; le délai par défaut (3 jours + 1 par 8 h) est un exemple. | Client |
| 7 | **Accès à l'image** : le dépôt est privé, donc l'image publiée l'est aussi. | Le script d'installation ne peut pas la télécharger sans un compte autorisé. | Propriétaire du dépôt |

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
