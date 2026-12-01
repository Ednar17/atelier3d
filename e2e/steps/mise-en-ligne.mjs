// Étapes de la liste de contrôle avant ouverture (calculée par le serveur).
import { Then } from '@cucumber/cucumber';
import { expect } from '@playwright/test';

Then('la liste de contrôle indique « à faire » pour {string}', async function (label) {
  const item = this.page.locator('#checklist li', { hasText: label });
  await expect(item).toHaveCount(1);
  await expect(item).toContainText('(à faire)');
  await expect(item).not.toHaveClass(/\bok\b/);
});
