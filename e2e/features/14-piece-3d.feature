# language: fr
Fonctionnalité: Examiner la pièce en 3D avant de commander
  En tant que client
  Je veux voir sur la pièce ce qui posera problème à l'impression et comparer les orientations
  Afin de choisir en connaissance de cause, sans attendre l'avis de l'atelier

  Contexte:
    Étant donné que je suis sur la page de devis
    Et que j'ai chargé la pièce d'exemple

  Scénario: Les faces en surplomb sont signalées, et disparaissent avec une meilleure orientation
    Alors la légende de la pièce signale "Surplomb"
    Quand je demande l'orientation automatique
    Alors la légende de la pièce ne signale pas "Surplomb"

  Scénario: Ce qui dépasse du volume de la machine est signalé sur la pièce
    Quand je règle l'échelle à 1000 %
    Alors la légende de la pièce signale "Hors du plateau"
    Et un message indique que la pièce dépasse le volume imprimable

  Scénario: Comparer des orientations, chacune avec son prix
    Quand je compare des orientations
    Alors l'orientation "La moins chère" est proposée avec un prix et une durée
    Quand je choisis l'orientation "La moins chère"
    Alors aucun support n'est nécessaire

  Scénario: Couper la pièce à une hauteur pour voir l'intérieur
    Quand je coupe la pièce à mi-hauteur
    Alors la hauteur de coupe affichée est en millimètres

  Scénario: Les parois trop fines sont repérées sur la pièce
    Quand je règle l'échelle à 5 %
    Et que je repère les parois fines
    Alors les parois fines sont signalées en violet
    Et la légende de la pièce signale "Paroi fine"

  Scénario: Mesurer entre deux points de la pièce
    Quand je mesure entre deux points de la pièce
    Alors une distance en millimètres est affichée
