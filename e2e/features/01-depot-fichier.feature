# language: fr
Fonctionnalité: Déposer un fichier 3D et obtenir un prix
  En tant que client
  Je veux déposer mon fichier STL ou STEP
  Afin de connaître immédiatement le prix de son impression

  Contexte:
    Étant donné que je suis sur la page de devis

  Scénario: Un fichier STL donne un prix immédiat
    Quand je dépose le fichier STL d'un cube de 20 mm
    Alors le fichier affiché est "cube-20mm.stl"
    Et les dimensions affichées sont "20,0 × 20,0 × 20,0 mm"
    Et un prix total est affiché
    Et aucune erreur technique n'est survenue

  Scénario: Un fichier STEP est accepté comme un STL
    Quand je dépose le fichier STEP d'un cube de 10 mm
    Alors les dimensions affichées sont "10,0 × 10,0 × 10,0 mm"
    Et un prix total est affiché
    Et aucune erreur technique n'est survenue

  Scénario: Essayer le site sans fichier grâce à la pièce d'exemple
    Quand je charge la pièce d'exemple
    Alors les dimensions affichées sont "60,0 × 24,0 × 50,0 mm"
    Et un prix total est affiché

  Scénario: Un fichier endommagé est refusé avec un message clair
    Quand je dépose un fichier "piece.stl" illisible
    Alors le message d'erreur "Ce fichier est illisible ou endommagé." est affiché
    Et aucun prix n'est proposé

  Scénario: Un format non pris en charge est refusé
    Quand je dépose un fichier "photo.png" illisible
    Alors le message d'erreur "Format non pris en charge. Utilisez un fichier STL, STEP ou STP." est affiché
    Et aucun prix n'est proposé

  Scénario: Tant qu'aucun fichier n'est déposé, rien n'est commandable
    Alors aucun prix n'est proposé
    Et l'ajout au panier est impossible
