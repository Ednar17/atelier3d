import { startServer } from '../support/server.mjs';

/** Démarre le serveur une fois pour toute la campagne ; la fonction renvoyée l'arrête à la fin. */
export default async function globalSetup() {
  const server = await startServer(8101);
  process.env.E2E_DB_URL = server.dbUrl; // transmis aux tests pour vérifier la base directement
  return () => server.stop();
}
