// Journal des tests pour l'intégration continue (activé par karma.conf.cjs quand CI est défini).
//
// Sur la CI, le rapporteur « dots » ne dit ni la graine de l'ordre aléatoire ni le test en cours :
// quand le navigateur cesse de répondre (« ping timeout »), on ne savait pas quel test le bloquait.
// Ce fichier ne contient aucun test ; il ajoute à Jasmine un rapporteur qui écrit dans le journal :
//  - la graine de l'ordre aléatoire, au début (pour rejouer le même ordre) ;
//  - le nom de chaque test au moment où il démarre (envoyé avant qu'un éventuel blocage ne commence) ;
//  - à la fin de chaque test, sa durée et le plus long blocage du fil principal mesuré par le navigateur
//    (ligne « ⏱ » en plus quand ce blocage dépasse 1 s).
declare const __karma__: { config?: { journalDesTests?: boolean } } | undefined;

if (typeof __karma__ !== 'undefined' && __karma__.config?.journalDesTests) {
  const taches: PerformanceEntry[] = [];
  const observateur = PerformanceObserver.supportedEntryTypes?.includes('longtask')
    ? new PerformanceObserver((liste) => taches.push(...liste.getEntries()))
    : undefined;
  observateur?.observe({ type: 'longtask' });
  let debut = 0;
  jasmine.getEnv().addReporter({
    jasmineStarted: (infos) => console.log(`[journal] graine de l'ordre aléatoire : ${infos.order?.seed ?? 'inconnue'}`),
    specStarted: (test) => {
      debut = performance.now();
      console.log(`[journal] ▶ ${test.fullName}`);
    },
    specDone: (test) => {
      taches.push(...(observateur?.takeRecords() ?? []));
      const pendant = taches.splice(0).filter((t) => t.startTime >= debut).map((t) => t.duration);
      const plusLong = Math.max(0, ...pendant);
      const total = pendant.reduce((a, b) => a + b, 0);
      console.log(`[journal] ■ ${Math.round(performance.now() - debut)} ms · plus long blocage ${Math.round(plusLong)} ms (${Math.round(total)} ms au total) · ${test.fullName}`);
      if (plusLong >= 1000) {
        console.log(`[journal] ⏱ ${test.fullName} : fil principal bloqué ${Math.round(plusLong)} ms d'affilée (${Math.round(total)} ms au total)`);
      }
    },
  });
}
