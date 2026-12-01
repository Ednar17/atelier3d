# language: fr
@administration
Fonctionnalité: Une vitrine qui rassure
  En tant que client
  Je veux voir de vraies réalisations, connaître le délai et comprendre les matières
  Afin de commander en confiance

  Scénario: Le gérant ajoute une réalisation et le client la voit sur l'accueil
    Étant donné que je suis connecté à l'administration
    Quand j'ajoute la réalisation "Vase spirale orange" avec sa photo
    Alors l'administration affiche le message "Réalisation ajoutée."
    Quand j'ouvre la page de devis
    Alors la rubrique des réalisations montre "Vase spirale orange"

  Scénario: Sans réalisation, la rubrique n'apparaît pas
    Quand j'ouvre la page de devis
    Alors la rubrique des réalisations n'est pas affichée

  Scénario: Le devis annonce un délai estimé
    Étant donné que je suis sur la page de devis
    Et que j'ai chargé la pièce d'exemple
    Alors le devis indique un délai estimé en jours ouvrés

  Scénario: La fiche de la matière aide à choisir
    Étant donné que je suis sur la page de devis
    Et que j'ai chargé la pièce d'exemple
    Quand je choisis la matière "PETG"
    Alors la fiche de la matière indique "Tient jusque vers 75 °C"

  Scénario: Une page légale non rédigée le dit clairement
    Quand j'ouvre la page "Mentions légales" depuis le pied de page
    Alors la page indique qu'elle est à compléter par l'atelier
