# language: fr
Fonctionnalité: Passer commande en toute sécurité
  En tant que gérant de l'atelier
  Je veux que les montants soient toujours calculés par le serveur
  Afin que personne ne puisse payer un autre prix que le vrai

  Scénario: Commander une pièce sur mesure et un objet du catalogue ensemble
    Étant donné que je suis sur la page de devis
    Et que j'ai chargé la pièce d'exemple
    Quand j'ajoute la pièce au panier
    Et que je vais sur la boutique
    Et que j'ajoute le produit "Crochet mural" au panier
    Alors le panier comporte 2 lignes
    Quand je valide la commande
    Alors la commande est enregistrée avec un numéro
    Et le total confirmé est celui que le panier affichait
    Et une commande supplémentaire existe en base de données
    Et le panier est vide

  Scénario: Sans adresse e-mail valide, la commande ne part pas
    Étant donné que je suis sur la boutique
    Quand j'ajoute le produit "Crochet mural" au panier
    Alors la commande ne peut pas être validée
    Et le panier explique à quoi sert l'adresse e-mail
    Quand je saisis l'adresse e-mail "pas-une-adresse" pour la commande
    Alors la commande ne peut pas être validée
    Et aucune commande n'est enregistrée en base de données

  Scénario: La pièce sur mesure est commandée au prix annoncé par le devis
    Étant donné que je suis sur la page de devis
    Et que j'ai chargé la pièce d'exemple
    Quand je règle la quantité à 5
    Et que j'ajoute la pièce au panier
    Alors le total du panier est celui annoncé par le devis

  Scénario: Un panier trafiqué avec un faux prix est refusé
    Étant donné que mon panier a été modifié à la main pour imposer un prix de 1 centime au produit "crochet"
    Quand j'ouvre le panier
    Alors la commande est refusée avec le message "Requête invalide."
    Et la validation de la commande est impossible
    Et aucune commande n'est enregistrée en base de données

  Scénario: Un panier trafiqué avec un produit inexistant est refusé
    Étant donné que mon panier a été modifié à la main pour contenir le produit inconnu "lingot-or"
    Quand j'ouvre le panier
    Alors la commande est refusée avec le message "Référence inconnue."
    Et la validation de la commande est impossible

  Scénario: Un nom de fichier malveillant reste un simple texte
    Étant donné que je suis sur la page de devis
    Quand je dépose un cube STL nommé "<img src=x onerror=window.pirate=1>.stl"
    Et que j'ajoute la pièce au panier
    Alors le panier affiche la ligne "<img src=x onerror=window.pirate=1>.stl"
    Et aucun script injecté n'a été exécuté
