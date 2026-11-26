// Tests d'acceptation : scénarios Gherkin (en français) joués dans un vrai navigateur.
//   npm run test:acceptance           → ordinateur
//   npm run test:acceptance:mobile    → téléphone (390 × 844, tactile)
export default {
  paths: ['e2e/features/**/*.feature'],
  import: ['e2e/support/world.mjs', 'e2e/steps/**/*.mjs'],
  format: ['progress', 'html:reports/acceptation.html'],
  // Une fois les scénarios joués et le rapport écrit, on termine le processus sans attendre :
  // sous Linux, le navigateur WebKit peut ne jamais finir de se fermer et bloquer la sortie.
  forceExit: true,
};
