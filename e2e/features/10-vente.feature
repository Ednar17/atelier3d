# language: fr
@administration
Fonctionnalité: Livraison, TVA et paiement
  En tant que client
  Je veux savoir ce que coûte l'envoi, ce que je paie de TVA, et pouvoir payer en ligne
  Afin de commander sans mauvaise surprise

  Scénario: Le retrait à l'atelier est gratuit, l'envoi est facturé selon le poids
    Étant donné que je suis sur la boutique
    Et que j'ajoute le produit "Crochet mural" au panier
    Alors le panier ne facture aucun envoi
    Et le total du panier est "4,90 €"
    Quand je choisis la livraison par envoi
    Alors le panier facture un envoi de "6,90 €"
    Et le total du panier est "11,80 €"
    Quand je choisis le retrait à l'atelier
    Alors le panier ne facture aucun envoi
    Et le total du panier est "4,90 €"

  # Mis de côté en CI sur iPhone seulement (1er décembre 2026) : sous WebKit Linux, le clic sur
  # « Valider la commande » attend 30 s sans aboutir. Passe sur ordinateur, mobile et Pixel.
  # À revoir : voir docs/PASSATION.md, « Scénario mis de côté ».
  @instable-iphone
  Scénario: Une commande envoyée garde l'adresse pour le gérant
    Étant donné que je suis sur la boutique
    Et que j'ajoute le produit "Crochet mural" au panier
    Quand je choisis la livraison par envoi
    Et que je saisis l'adresse de livraison "12 rue des Lilas", "75011", "Paris"
    Et que je valide la commande
    Alors la commande est enregistrée avec un numéro
    Quand je me connecte à l'administration
    Et que j'ouvre l'onglet "Commandes" de l'administration
    Alors la commande la plus récente est à envoyer au "12 rue des Lilas"

  Scénario: Avec la TVA, le panier détaille la TVA comprise dans le prix
    Étant donné que je suis connecté à l'administration
    Quand je règle la TVA à 20 %
    Alors l'administration affiche le message "Règles de vente enregistrées. Elles s’appliquent dès maintenant aux commandes."
    Quand je vais sur la boutique
    Et que j'ajoute le produit "Crochet mural" au panier
    Alors le panier indique une TVA de 20 % comprise dans le total
    Et le total du panier est "4,90 €"

  Scénario: Un paiement en ligne fait passer la commande à « payée » et ouvre la facture
    Étant donné que je suis sur la boutique
    Et que j'ajoute le produit "Crochet mural" au panier
    Et que je valide la commande
    Et que la commande est enregistrée avec un numéro
    Quand je paie en ligne
    Alors la page de suivi indique l'état "Payée"
    Quand j'ouvre la facture depuis la page de suivi
    Alors la facture porte un numéro de facture
    Et la facture indique que la TVA n'est pas applicable
