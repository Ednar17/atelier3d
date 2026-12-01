# language: fr
Fonctionnalité: Savoir si le site est prêt à ouvrir
  En tant que gérant de l'atelier
  Je veux voir ce qui reste à régler avant l'ouverture au public
  Afin de ne rien oublier d'important

  Scénario: La liste de contrôle reflète l'état réel du site
    Étant donné que je suis connecté à l'administration
    Quand j'ouvre l'onglet "Mise en ligne" de l'administration
    Alors la liste de contrôle indique « à faire » pour "Identifiants de départ remplacés"
    Et la liste de contrôle indique « à faire » pour "Site servi en HTTPS"
    Et la liste de contrôle indique « à faire » pour "Pages légales rédigées"
