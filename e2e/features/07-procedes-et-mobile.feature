# language: fr
Fonctionnalité: Procédés proposés et confort sur tous les écrans
  En tant que visiteur
  Je veux savoir ce que l'atelier propose et utiliser le site sur mon téléphone
  Afin de commander où que je sois

  Scénario: L'impression FDM est disponible, les autres procédés sont annoncés
    Étant donné que je suis sur la page de devis
    Alors le procédé "Impression FDM" est disponible
    Et le procédé "Impression résine" est annoncé comme bientôt disponible
    Et le procédé "Découpe laser" est annoncé comme bientôt disponible

  Scénario: La page de devis tient dans la largeur de l'écran
    Étant donné que je suis sur la page de devis
    Quand je charge la pièce d'exemple
    Alors la page tient dans la largeur de l'écran
    Et un prix total est affiché

  Scénario: La boutique tient dans la largeur de l'écran
    Étant donné que je suis sur la boutique
    Alors la page tient dans la largeur de l'écran

  Scénario: Passer de la boutique au devis sur mesure
    Étant donné que je suis sur la boutique
    Quand je vais sur la page de devis
    Alors la zone de dépôt de fichier est visible
