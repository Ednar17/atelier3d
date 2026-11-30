# language: fr
Fonctionnalité: Suivre sa commande
  En tant que client de l'atelier
  Je veux voir où en est ma commande sans créer de compte
  Afin de savoir quand elle sera prête

  Scénario: Le gérant fait avancer une commande et le client voit l'état sur sa page de suivi
    Étant donné que je suis sur la boutique
    Et que j'ajoute le produit "Crochet mural" au panier
    Et que je valide la commande
    Et que la commande est enregistrée avec un numéro
    Quand je suis le lien de suivi de ma commande
    Alors la page de suivi indique l'état "En attente de paiement"
    Quand je me connecte à l'administration
    Et que j'ouvre l'onglet "Commandes" de l'administration
    Et que je fais passer la commande la plus récente à "Payée"
    Et que je fais passer la commande la plus récente à "En impression"
    Et que j'expédie la commande la plus récente avec le numéro de suivi "6A123456789"
    Et que je rouvre ma page de suivi
    Alors la page de suivi indique l'état "Expédiée"
    Et la page de suivi indique le numéro de suivi "6A123456789"
    Et la page de suivi ne montre pas l'adresse e-mail du client

  Scénario: Un lien de suivi inventé ne montre aucune commande
    Quand j'ouvre la page de suivi "lien-invente-0000000000000000"
    Alors la page de suivi indique que le lien n'est pas valable
