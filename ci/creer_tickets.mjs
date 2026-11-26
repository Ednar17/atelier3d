// Crée un ticket GitHub par cas d'usage (un par fichier e2e/features/*.feature), pour que le
// client confirme que chaque parcours correspond à son besoin.
//
//   node ci/creer_tickets.mjs                 aperçu : écrit les tickets dans reports/tickets/, n'envoie rien
//   node ci/creer_tickets.mjs --envoyer       crée les tickets dans GitHub
//
// Pour --envoyer, deux variables d'environnement :
//   GITHUB_REPOSITORY  dépôt, sous la forme compte/depot
//   GITHUB_TOKEN       jeton d'accès avec le droit d'écrire les tickets (jamais écrit dans le dépôt)
//
// Un ticket déjà créé (même titre) n'est pas recréé : le script peut être relancé sans doublon.
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const FEATURES = path.join(ROOT, 'e2e', 'features');
const LABELS = ['cas-d-usage', 'à confirmer'];

/** Lit un fichier Gherkin : titre, récit (« En tant que… ») et scénarios avec leurs étapes. */
export function parseFeature(text) {
  const feature = { title: '', story: [], scenarios: [] };
  let scenario = null;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith('#') || line.startsWith('@')) continue;
    const head = line.match(/^(Fonctionnalité|Scénario|Plan du scénario|Exemples)\s*:\s*(.*)$/i);
    const kind = head?.[1].toLowerCase();
    if (kind === 'fonctionnalité') feature.title = head[2];
    else if (kind === 'exemples') scenario?.steps.push('Exemples :');
    else if (head) feature.scenarios.push((scenario = { title: head[2], steps: [] }));
    else if (scenario) scenario.steps.push(line);
    else feature.story.push(line);
  }
  return feature;
}

export function toIssue(file, feature) {
  const lines = [
    `**Cas d'usage à confirmer** — tiré de \`e2e/features/${file}\`.`,
    '',
    ...feature.story.map((l) => `> ${l}`),
    '',
    'Chaque scénario ci-dessous est rejoué automatiquement à chaque modification du site, sur ordinateur et sur téléphone.',
    '',
    '**Ce qui vous est demandé :** cochez chaque scénario qui correspond bien à votre besoin. Si un scénario est faux, incomplet ou manquant, dites-le en commentaire.',
    '',
  ];
  for (const scenario of feature.scenarios) {
    lines.push(`- [ ] **${scenario.title}**`);
    for (const step of scenario.steps) lines.push(`  - ${step.replaceAll('|', '\\|')}`);
  }
  lines.push('', 'Une fois tous les scénarios cochés, fermez le ticket : le cas d\'usage est validé.');
  return { title: `Cas d'usage à confirmer : ${feature.title}`, description: lines.join('\n') };
}

export function buildIssues() {
  return readdirSync(FEATURES).filter((f) => f.endsWith('.feature')).sort()
    .map((file) => toIssue(file, parseFeature(readFileSync(path.join(FEATURES, file), 'utf8'))));
}

async function send(issues) {
  const { GITHUB_REPOSITORY, GITHUB_TOKEN } = process.env;
  if (!GITHUB_REPOSITORY || !GITHUB_TOKEN) {
    console.error('Définissez GITHUB_REPOSITORY et GITHUB_TOKEN (voir l\'en-tête de ce fichier).');
    return 2;
  }
  const api = `https://api.github.com/repos/${GITHUB_REPOSITORY}/issues`;
  const headers = { Authorization: `Bearer ${GITHUB_TOKEN}`, Accept: 'application/vnd.github+json', 'Content-Type': 'application/json' };

  const existing = new Set();
  for (let page = 1; ; page++) {
    const response = await fetch(`${api}?labels=cas-d-usage&state=all&per_page=100&page=${page}`, { headers });
    if (!response.ok) {
      console.error(`Lecture des tickets impossible : ${response.status} ${await response.text()}`);
      return 1;
    }
    const batch = await response.json();
    batch.forEach((issue) => existing.add(issue.title));
    if (batch.length < 100) break;
  }

  let failed = 0;
  for (const issue of issues) {
    if (existing.has(issue.title)) {
      console.log(`déjà présent  ${issue.title}`);
      continue;
    }
    const response = await fetch(api, { method: 'POST', headers, body: JSON.stringify({ title: issue.title, body: issue.description, labels: LABELS }) });
    if (response.ok) console.log(`créé          ${(await response.json()).html_url}`);
    else {
      failed += 1;
      console.error(`échec         ${issue.title} : ${response.status} ${await response.text()}`);
    }
  }
  return failed ? 1 : 0;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const issues = buildIssues();
  if (process.argv.includes('--envoyer')) process.exit(await send(issues));
  const out = path.join(ROOT, 'reports', 'tickets');
  mkdirSync(out, { recursive: true });
  issues.forEach((issue, i) => writeFileSync(path.join(out, `${String(i + 1).padStart(2, '0')}.md`), `# ${issue.title}\n\n${issue.description}\n`));
  console.log(`${issues.length} tickets préparés dans reports/tickets/ (rien n'a été envoyé).`);
  issues.forEach((issue) => console.log(` - ${issue.title}`));
}
