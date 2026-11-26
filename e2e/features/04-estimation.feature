# language: fr
Fonctionnalité: Estimer le coût de l'impression
  En tant que client
  Je veux voir le prix évoluer avec mes réglages
  Afin d'ajuster ma commande à mon budget

  Contexte:
    Étant donné que je suis sur la page de devis
    Et que j'ai chargé la pièce d'exemple

  Scénario: Le détail du prix est transparent
    Alors le détail de l'estimation indique le poids, la durée, la matière et le temps machine
    Et le total est égal au prix unitaire multiplié par la quantité plus la préparation

  Scénario: Une matière technique coûte plus cher
    Quand je choisis la matière "TPU"
    Alors le prix total a augmenté

  Scénario: Une impression plus fine coûte plus cher
    Quand je choisis la qualité "Fin — 0,12 mm"
    Alors le prix total a augmenté

  Scénario: Un remplissage plus dense coûte plus cher
    Quand je règle le remplissage à 100 %
    Alors le prix total a augmenté

  Plan du Scénario: La remise dépend de la quantité commandée
    Quand je règle la quantité à <quantité>
    Alors la remise affichée est "<remise>"
    Et le total est égal au prix unitaire multiplié par la quantité plus la préparation

    Exemples:
      | quantité | remise |
      | 1        | —      |
      | 4        | —      |
      | 5        | −5 %   |
      | 10       | −10 %  |
      | 25       | −15 %  |
