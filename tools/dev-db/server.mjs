// PostgreSQL 17 real (PGlite, WASM) expuesto por el protocolo de Postgres en un puerto local.
// Uso: node server.mjs [--port 5433] [--host 127.0.0.1] [--data ./.pglite-data | memory://] [--max-connections 1]
// Las variables PGLITE_PORT / PGLITE_HOST / PGLITE_DATA tambien se aceptan.
import { PGlite } from '@electric-sql/pglite';
import { pg_trgm } from '@electric-sql/pglite/contrib/pg_trgm';
import { btree_gist } from '@electric-sql/pglite/contrib/btree_gist';
import { PGLiteSocketServer } from '@electric-sql/pglite-socket';

function arg(name, env, dflt) {
  const i = process.argv.indexOf(`--${name}`);
  if (i > -1 && process.argv[i + 1]) return process.argv[i + 1];
  return process.env[env] ?? dflt;
}

const port = Number(arg('port', 'PGLITE_PORT', '5433'));
const host = arg('host', 'PGLITE_HOST', '127.0.0.1');
const data = arg('data', 'PGLITE_DATA', 'memory://');
const maxConnections = Number(arg('max-connections', 'PGLITE_MAX_CONNECTIONS', '1'));

if (host !== '127.0.0.1' && host !== 'localhost') {
  console.error('PGlite no tiene autenticacion: solo se permite escuchar en localhost.');
  process.exit(2);
}

const db = await PGlite.create({ dataDir: data, extensions: { pg_trgm, btree_gist } });
await db.exec('create extension if not exists pg_trgm; create extension if not exists btree_gist;');
const server = new PGLiteSocketServer({ db, port, host, maxConnections });
await server.start();
// Linea que los tests esperan para saber que esta listo.
console.log(`PGLITE_READY ${host}:${port} data=${data}`);

async function shutdown() {
  try { await server.stop(); await db.close(); } finally { process.exit(0); }
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
