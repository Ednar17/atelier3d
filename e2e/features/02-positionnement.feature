# language: fr
Fonctionnalité: Positionner la pièce sur le plateau
  En tant que client
  Je veux orienter ma pièce comme je le souhaite
  Afin de choisir la façon dont elle sera imprimée

  Contexte:
    Étant donné que je suis sur la page de devis
    Et que j'ai chargé la pièce d'exemple

  Scénario: Tourner la pièce change son encombrement
    Quand je tourne la pièce de 90° autour de l'axe X
    Alors les dimensions affichées sont "60,0 × 50,0 × 24,0 mm"

  Scénario: Tourner autour de l'axe vertical garde la même hauteur
    Quand je tourne la pièce de 90° autour de l'axe Z
    Alors les dimensions affichées sont "24,0 × 60,0 × 50,0 mm"

  Scénario: L'orientation automatique supprime le besoin de supports
    Quand je demande l'orientation automatique
    Alors aucun support n'est nécessaire
    Et le prix total a baissé

  Scénario: Revenir à la position de départ
    Quand je tourne la pièce de 90° autour de l'axe X
    Et que je réinitialise la position
    Alors les dimensions affichées sont "60,0 × 24,0 × 50,0 mm"

  Scénario: Agrandir la pièce augmente le prix
    Quand je règle l'échelle à 200 %
    Alors les dimensions affichées sont "120,0 × 48,0 × 100,0 mm"
    Et le prix total a augmenté

  Scénario: Une pièce trop grande pour la machine ne peut pas être commandée
    Quand je règle l'échelle à 1000 %
    Alors un message indique que la pièce dépasse le volume imprimable
    Et aucun prix n'est proposé
    Et l'ajout au panier est impossible
