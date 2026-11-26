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

module.exports = function (config) {
  config.set({
    basePath: '',
    frameworks: ['jasmine', '@angular-devkit/build-angular'],
    plugins: [
      require('karma-jasmine'),
      require('karma-coverage'),
      require('@angular-devkit/build-angular/plugins/karma'),
      { 'launcher:Playwright': ['type', PlaywrightLauncher] },
    ],
    client: { jasmine: { random: true }, clearContext: false },
    reporters: ['progress'],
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
