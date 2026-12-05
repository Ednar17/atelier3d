// Configuration Karma : tests unitaires Angular dans un navigateur sans fenêtre.
//
// Le navigateur est piloté par Playwright (Edge ou Chrome déjà installés, aucun
// téléchargement) : le lanceur Chrome standard de Karma s'est montré instable sous
// Windows lorsqu'un autre navigateur occupe déjà le port de débogage.
const { chromium } = require('playwright-core');

function PlaywrightLauncher(baseBrowserDecorator) {
  baseBrowserDecorator(this);
  let browser;
  this.name = 'Playwright';
  this._start = (url) => {
    chromium
      // PW_CHANNEL=chromium : le Chromium fourni avec Playwright (intégration continue, sans Edge ni Chrome).
      .launch(['', 'chromium'].includes(process.env.PW_CHANNEL ?? 'msedge') ? {} : { channel: process.env.PW_CHANNEL ?? 'msedge' })
      .then(async (b) => {
        browser = b;
        await (await b.newPage()).goto(url);
      })
      .catch((err) => {
        console.error('Navigateur de test indisponible :', err.message);
        this._done('failure');
      });
  };
  this.on('kill', (done) => {
    Promise.resolve(browser && browser.close()).finally(done);
  });
}
PlaywrightLauncher.$inject = ['baseBrowserDecorator'];

// Récapitulatif des tests en échec, affiché à la fin : dans un journal d'intégration continue,
// les messages d'erreur sont sinon noyés parmi les lignes de progression.
function ResumeDesEchecs() {
  const failed = [];
  this.onSpecComplete = (browser, result) => {
    if (!result.success && !result.skipped) failed.push(result);
  };
  this.onRunComplete = () => {
    if (!failed.length) return;
    console.log(`\n===== ${failed.length} test(s) en échec =====`);
    for (const result of failed) {
      console.log(`\n✘ ${result.suite.join(' › ')} › ${result.description}`);
      for (const line of result.log) console.log('    ' + String(line).split('\n').slice(0, 4).join('\n    '));
    }
    console.log('=====================================\n');
  };
}

module.exports = function (config) {
  config.set({
    basePath: '',
    frameworks: ['jasmine', '@angular-devkit/build-angular'],
    plugins: [
      require('karma-jasmine'),
      require('karma-coverage'),
      require('@angular-devkit/build-angular/plugins/karma'),
      { 'launcher:Playwright': ['type', PlaywrightLauncher] },
      { 'reporter:resume-des-echecs': ['type', ResumeDesEchecs] },
    ],
    // 30 s par test : sans carte graphique (intégration continue), le rendu 3D est logiciel et lent.
    // journalDesTests : graine, test en cours et blocages du navigateur (src/journal-des-tests.spec.ts).
    client: {
      jasmine: { random: true, timeoutInterval: 30000 },
      clearContext: false,
      journalDesTests: !!(process.env.CI || process.env.JOURNAL_DES_TESTS),
    },
    reporters: [process.env.CI ? 'dots' : 'progress', 'resume-des-echecs'],
    coverageReporter: {
      dir: require('path').join(__dirname, '..', 'reports', 'couverture-front'),
      subdir: '.',
      check: { global: { statements: 100, branches: 100, functions: 100, lines: 100 } },
      reporters: [{ type: 'html' }, { type: 'text-summary' }, { type: 'text' }, { type: 'cobertura', file: 'cobertura.xml' }],
    },
    browsers: ['Playwright'],
    captureTimeout: 120000,
    browserNoActivityTimeout: 120000,
    restartOnFileChange: false,
  });
};
