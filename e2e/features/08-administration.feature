# language: fr
@administration
Fonctionnalité: Régler soi-même les prix, la machine et le catalogue
  En tant que gérant de l'atelier
  Je veux modifier mes tarifs, ma machine et mes produits depuis un écran protégé
  Afin de ne dépendre de personne pour tenir mon site à jour

  Scénario: L'administration reste fermée sans le bon mot de passe
    Étant donné que je suis sur la page d'administration
    Quand je saisis le mot de passe administrateur "ce-n-est-pas-le-bon"
    Alors l'administration affiche le message "Identifiant ou mot de passe incorrect."
    Et les réglages de l'atelier ne sont pas visibles

  Scénario: Les identifiants de départ sont signalés comme provisoires
    Étant donné que je suis connecté à l'administration
    Alors l'administration m'invite à remplacer les identifiants de départ

  Scénario: Un visiteur ne peut pas lire les réglages sans être connecté
    Quand un visiteur interroge directement les réglages de l'administration
    Alors la réponse est un refus sans aucune donnée

  Scénario: Ajouter un produit le met en vente dans la boutique
    Étant donné que je suis connecté à l'administration
    Quand j'ajoute au catalogue le produit "Dessous de verre" en catégorie "Maison" au prix de "7,00" euros
    Alors l'administration affiche le message "« Dessous de verre » ajouté."
    Quand je vais sur la boutique
    Alors la boutique propose "Dessous de verre" au prix de "7,00 €"

  Scénario: Changer le prix d'un produit change le prix facturé
    Étant donné que je suis connecté à l'administration
    Et que le produit "Dessous de verre" existe au prix de "7,00" euros
    Quand je fixe le prix du produit "Dessous de verre" à "8,50" euros
    Et que je vais sur la boutique
    Alors la boutique propose "Dessous de verre" au prix de "8,50 €"
    Quand j'ajoute le produit "Dessous de verre" au panier
    Alors le total du panier est de "8,50 €"

  Scénario: Retirer un produit de la vente sans le supprimer
    Étant donné que je suis connecté à l'administration
    Et que le produit "Dessous de verre" existe au prix de "7,00" euros
    Quand je retire de la vente le produit "Dessous de verre"
    Et que je vais sur la boutique
    Alors la boutique ne propose pas "Dessous de verre"
    Quand je reviens à l'administration des produits
    Alors l'administration liste toujours le produit "Dessous de verre"

  Scénario: Supprimer un produit le retire de la boutique
    Étant donné que je suis connecté à l'administration
    Et que le produit "Dessous de verre" existe au prix de "7,00" euros
    Quand je supprime du catalogue le produit "Dessous de verre"
    Alors l'administration affiche le message "« Dessous de verre » supprimé."
    Quand je vais sur la boutique
    Alors la boutique ne propose pas "Dessous de verre"

  Scénario: Modifier les frais de préparation change le devis des clients
    Étant donné que je suis connecté à l'administration
    Quand je fixe les frais de préparation à "4,50" euros
    Alors l'administration affiche le message "Tarifs enregistrés. Ils s’appliquent dès maintenant aux devis."
    Quand j'ouvre la page de devis
    Et que j'ai chargé la pièce d'exemple
    Alors le devis indique des frais de préparation de "4,50 €"

  Scénario: Caler la durée sur les impressions réelles change le prix d'un devis
    Étant donné que je suis connecté à l'administration
    Et que j'ouvre la page de devis
    Et que j'ai chargé la pièce d'exemple
    Et que je note le prix total du devis
    Quand je règle la correction de la durée de la machine à "1,5"
    Alors l'administration affiche le message "Réglages de la machine enregistrés. Ils s’appliquent dès maintenant aux devis."
    Quand j'ouvre la page de devis
    Et que j'ai chargé la pièce d'exemple
    Alors le prix total a augmenté

  Scénario: Une remise incohérente est refusée et rien ne change
    Étant donné que je suis connecté à l'administration
    Quand je règle la première tranche de remise à 1 pièce
    Alors l'administration affiche un message commençant par "Saisie refusée"
    Quand je recharge l'administration
    Alors la première tranche de remise commence à 5 pièces

  Scénario: Consulter les commandes reçues
    Étant donné que je suis sur la boutique
    Et que j'ajoute le produit "Crochet mural" au panier
    Et que je valide la commande
    Et que la commande est enregistrée avec un numéro
    Quand je me connecte à l'administration
    Et que j'ouvre l'onglet "Commandes" de l'administration
    Alors la liste des commandes contient une commande de "Crochet mural"
    Et cette commande indique l'adresse e-mail du client

  Scénario: Supprimer une commande efface les coordonnées du client
    Étant donné que je suis sur la boutique
    Et que j'ajoute le produit "Crochet mural" au panier
    Et que je valide la commande
    Et que la commande est enregistrée avec un numéro
    Quand je me connecte à l'administration
    Et que j'ouvre l'onglet "Commandes" de l'administration
    Et que je supprime la commande la plus récente
    Alors l'administration affiche un message commençant par "Commande"
    Et une commande de moins existe en base de données

  Scénario: Le fichier de la pièce part avec la commande, le gérant le télécharge puis l'efface
    Étant donné que je suis sur la page de devis
    Et que je dépose un cube STL nommé "piece-client.stl"
    Et que j'ajoute la pièce au panier
    Et que je valide la commande
    Et que la commande est enregistrée avec un numéro
    Alors le panier confirme l'envoi du fichier "piece-client.stl" à l'atelier
    Quand je me connecte à l'administration
    Et que j'ouvre l'onglet "Commandes" de l'administration
    Alors je télécharge depuis la commande la plus récente le fichier envoyé par le client
    Quand je supprime la commande la plus récente
    Alors le fichier de cette commande n'est plus téléchargeable

  Scénario: Se déconnecter referme l'administration
    Étant donné que je suis connecté à l'administration
    Quand je me déconnecte de l'administration
    Alors les réglages de l'atelier ne sont pas visibles
    Et un visiteur interroge directement les réglages de l'administration
    Et la réponse est un refus sans aucune donnée
