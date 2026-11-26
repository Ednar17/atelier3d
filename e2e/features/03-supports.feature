# language: fr
Fonctionnalité: Générer les supports d'impression
  En tant que client
  Je veux voir où ma pièce a besoin de supports
  Afin de comprendre leur effet sur le prix et de choisir en connaissance de cause

  Contexte:
    Étant donné que je suis sur la page de devis

  Scénario: Une pièce avec des surplombs reçoit des supports
    Quand je charge la pièce d'exemple
    Alors des supports sont générés
    Et le retrait des supports est facturé

  Scénario: Une pièce posée à plat n'a pas besoin de supports
    Quand je dépose le fichier STL d'un cube de 20 mm
    Alors aucun support n'est nécessaire
    Et le retrait des supports n'est pas facturé

  Scénario: Renoncer aux supports baisse le prix mais affiche un avertissement
    Étant donné que j'ai chargé la pièce d'exemple
    Quand je désactive les supports
    Alors un avertissement signale le risque d'impression sans supports
    Et le prix total a baissé
    Et le retrait des supports n'est pas facturé

  Scénario: Réactiver les supports rétablit le prix initial
    Étant donné que j'ai chargé la pièce d'exemple
    Quand je désactive les supports
    Et que j'active les supports
    Alors des supports sont générés
    Et le prix total a augmenté
