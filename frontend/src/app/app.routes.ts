import { Routes } from '@angular/router';

const legal = () => import('./pages/legal.component').then((m) => m.LegalComponent);

// Chargement différé : la boutique ne télécharge pas le moteur 3D, et inversement.
// data.description : balise description et Open Graph ; data.noindex : page jamais indexée.
export const routes: Routes = [
  { path: '', title: 'Atelier 3D — Impression 3D à la demande, prix immédiat', loadComponent: () => import('./pages/home.component').then((m) => m.HomeComponent),
    data: { description: 'Déposez un fichier STL, STEP, 3MF ou OBJ, orientez la pièce, générez les supports et obtenez un prix d’impression 3D immédiat.' } },
  { path: 'boutique', title: 'Atelier 3D — Boutique', loadComponent: () => import('./pages/boutique.component').then((m) => m.BoutiqueComponent),
    data: { description: 'Objets imprimés en 3D à la commande, dans la couleur de votre choix.' } },
  { path: 'admin', title: 'Atelier 3D — Administration', loadComponent: () => import('./pages/admin.component').then((m) => m.AdminComponent), data: { noindex: true } },
  { path: 'suivi/:token', title: 'Atelier 3D — Suivi de commande', loadComponent: () => import('./pages/suivi.component').then((m) => m.SuiviComponent), data: { noindex: true } },
  { path: 'facture/:token', title: 'Atelier 3D — Facture', loadComponent: () => import('./pages/facture.component').then((m) => m.FactureComponent), data: { noindex: true } },
  { path: 'mentions-legales', title: 'Atelier 3D — Mentions légales', loadComponent: legal, data: { slug: 'mentions-legales', description: 'Mentions légales du site.' } },
  { path: 'cgv', title: 'Atelier 3D — Conditions générales de vente', loadComponent: legal, data: { slug: 'cgv', description: 'Conditions générales de vente.' } },
  { path: 'confidentialite', title: 'Atelier 3D — Confidentialité', loadComponent: legal, data: { slug: 'confidentialite', description: 'Politique de confidentialité et données personnelles.' } },
  { path: '**', redirectTo: '' },
];
