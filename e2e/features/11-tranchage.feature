# language: fr
Fonctionnalité: Prix ferme par tranchage
  En tant que gérant de l'atelier
  Je veux que chaque pièce commandée soit tranchée par un vrai moteur
  Afin de facturer juste et d'imprimer exactement ce qui a été chiffré

  Scénario: La pièce commandée est tranchée, son prix ferme s'écarte de l'estimation et c'est signalé
    Étant donné que je suis sur la page de devis
    Et que je dépose un cube STL nommé "piece-tranchee.stl"
    Et que j'ajoute la pièce au panier
    Et que je valide la commande
    Et que la commande est enregistrée avec un numéro
    Et que le panier confirme l'envoi du fichier "piece-tranchee.stl" à l'atelier
    Quand je me connecte à l'administration
    Et que j'ouvre l'onglet "Commandes" de l'administration
    Alors la commande la plus récente a un prix ferme issu du tranchage
    Et la commande la plus récente est marquée « prix à confirmer »
    Et le G-code de la commande la plus récente est téléchargeable
