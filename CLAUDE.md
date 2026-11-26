# Atelier 3D — consignes pour Claude

Site de devis d'impression 3D et boutique. Backend FastAPI (Python 3.12) + PostgreSQL, front
Angular 22, scénarios Gherkin. **Lire `docs/PASSATION.md` avant toute modification** : il contient
l'historique, les décisions à respecter, les pièges connus et la liste de ce qui reste à faire.

## Règles du projet

- Répondre et écrire (code commenté, tests, documentation, interface) **en français**.
- Le navigateur n'envoie jamais de prix ; tout montant est calculé par le serveur.
- Aucun style ni script en ligne : les styles vont dans `frontend/src/styles.css` (CSP stricte).
- Une écriture en base = une transaction validée avant la réponse, annulée à la moindre erreur.
- Aucun secret dans le dépôt (`.env` est ignoré par Git).
- Tout comportement nouveau est testé ; la couverture doit rester à 100 % (sinon `npm test` échoue).
- Ne pas affirmer qu'une chose fonctionne sans l'avoir exécutée ; dire ce qui n'a pas été vérifié.
- En fin de séance, mettre à jour `docs/PASSATION.md` (état, décisions, pièges, suite) : c'est la mémoire du projet.

## Commandes

```
npm run build                # compile le front
npm start                    # site sur http://localhost:8000
npm test                     # toutes les suites
npm run test:docker          # système + acceptation contre l'image Linux et PostgreSQL
backend/.venv/Scripts/python -m ruff check backend --config backend/ruff.toml
```

Node 22.22 ou plus récent est requis. Détails : `docs/DEVELOPPEMENT.md`.
Architecture et sécurité : `docs/ARCHITECTURE.md`.
