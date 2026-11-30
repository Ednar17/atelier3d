import { Routes } from '@angular/router';

// Chargement différé : la boutique ne télécharge pas le moteur 3D, et inversement.
export const routes: Routes = [
  { path: '', title: 'Atelier 3D — Impression 3D à la demande, prix immédiat', loadComponent: () => import('./pages/home.component').then((m) => m.HomeComponent) },
  { path: 'boutique', title: 'Atelier 3D — Boutique', loadComponent: () => import('./pages/boutique.component').then((m) => m.BoutiqueComponent) },
  { path: 'admin', title: 'Atelier 3D — Administration', loadComponent: () => import('./pages/admin.component').then((m) => m.AdminComponent) },
  { path: 'suivi/:token', title: 'Atelier 3D — Suivi de commande', loadComponent: () => import('./pages/suivi.component').then((m) => m.SuiviComponent) },
  { path: 'facture/:token', title: 'Atelier 3D — Facture', loadComponent: () => import('./pages/facture.component').then((m) => m.FactureComponent) },
  { path: '**', redirectTo: '' },
];
