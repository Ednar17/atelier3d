# language: fr
Fonctionnalité: Acheter des objets du catalogue
  En tant que client
  Je veux parcourir la boutique et remplir mon panier
  Afin d'acheter des objets déjà référencés sans fournir de fichier

  Contexte:
    Étant donné que je suis sur la boutique

  Scénario: Tout le catalogue est présenté
    Alors 8 produits sont affichés
    Et aucune erreur technique n'est survenue

  Scénario: Filtrer par catégorie
    Quand je filtre la catégorie "Bureau"
    Alors 2 produits sont affichés
    Et tous les produits affichés sont de la catégorie "Bureau"

  Scénario: Ajouter un produit au panier
    Quand j'ajoute le produit "Support de téléphone" au panier
    Alors le panier contient 1 article
    Et le panier affiche la ligne "Support de téléphone"
    Et le total du panier est "9,90 €"

  Scénario: Choisir la couleur d'un produit
    Quand j'ajoute le produit "Crochet mural" en "Noir" au panier
    Alors le panier affiche la ligne "Crochet mural" avec le détail "Noir"

  Scénario: Le même produit ajouté deux fois ne fait qu'une ligne
    Quand j'ajoute le produit "Crochet mural" au panier
    Et que j'ajoute le produit "Crochet mural" au panier
    Alors le panier contient 2 articles
    Et le panier comporte 1 ligne
    Et le total du panier est "9,80 €"

  Scénario: Modifier la quantité puis retirer une ligne
    Quand j'ajoute le produit "Cache-pot géométrique" au panier
    Et que j'augmente la quantité de la ligne 1
    Alors le total du panier est "29,00 €"
    Quand je retire la ligne 1 du panier
    Alors le panier est vide

  Scénario: Le panier est conservé quand je reviens plus tard
    Quand j'ajoute le produit "Abat-jour spirale" au panier
    Et que je recharge la page
    Alors le panier contient 1 article
