// PostgreSQL 17 real (PGlite, WASM) expuesto por el protocolo de Postgres en un puerto local.
// Uso: node server.mjs [--port 5433] [--host 127.0.0.1] [--data ./.pglite-data | memory://] [--max-connections 1]
// Las variables PGLITE_PORT / PGLITE_HOST / PGLITE_DATA tambien se aceptan.
import { PGlite } from '@electric-sql/pglite';
import { pg_trgm } from '@electric-sql/pglite/contrib/pg_trgm';
import { btree_gist } from '@electric-sql/pglite/contrib/btree_gist';
import { PGLiteSocketServer } from '@electric-sql/pglite-socket';
import net from 'node:net';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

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

// PGlite atiende UNA conexion a la vez y pglite-socket cierra las demas (y las reconexiones rapidas
// fallan mientras el manejador anterior no se ha liberado). Se le pone delante un proxy TCP que:
//  - serializa: encola a los clientes y los atiende de uno en uno (FIFO);
//  - reintenta la conexion interna si PGlite aun no esta libre;
//  - descarta lo que no sea un arranque de protocolo Postgres (p. ej. HTTP de un navegador).
const inner = join(mkdtempSync(join(tmpdir(), 'pglite-')), 'sock');
const server = new PGLiteSocketServer({ db, path: inner, maxConnections: 1 });
await server.start();

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const queue = [];
let busy = false;

function isPgStartup(buf) {
  if (buf.length < 8) return false;
  const len = buf.readInt32BE(0);
  const code = buf.readInt32BE(4);
  return len >= 8 && len < 10000 && (code === 196608 || code === 80877103 || code === 80877104 || code === 80877102);
}

async function connectInner() {
  for (let i = 0; i < 100; i++) {
    const ok = await new Promise((resolve) => {
      const s = net.connect(inner);
      s.once('connect', () => resolve(s));
      s.once('error', () => resolve(null));
    });
    if (ok) return ok;
    await sleep(50);
  }
  return null;
}

async function serve(client, first) {
  // reintenta si PGlite cierra sin responder (manejador anterior aun ocupado)
  for (let attempt = 0; attempt < 40 && !client.destroyed; attempt++) {
    const up = await connectInner();
    if (!up) break;
    const outcome = await new Promise((resolve) => {
      let gotData = false;
      let done = false;
      const finish = (v) => { if (!done) { done = true; resolve(v); } };
      up.on('data', (d) => { gotData = true; if (!client.destroyed) client.write(d); });
      up.on('close', () => finish(gotData ? 'served' : 'retry'));
      up.on('error', () => finish(gotData ? 'served' : 'retry'));
      client.on('data', (d) => { if (!up.destroyed) up.write(d); });
      client.on('close', () => { up.destroy(); finish('served'); });
      client.on('error', () => { up.destroy(); finish('served'); });
      client.resume();
      up.write(first);
    });
    client.removeAllListeners('data');
    client.removeAllListeners('close');
    client.removeAllListeners('error');
    client.on('error', () => {});
    if (outcome === 'served') break;
    await sleep(100);
  }
  client.destroy();
  await sleep(30); // deja que pglite-socket libere el manejador antes del siguiente cliente
}

async function pump() {
  if (busy) return;
  busy = true;
  while (queue.length) {
    const { client, first } = queue.shift();
    if (!client.destroyed) await serve(client, first);
  }
  busy = false;
}

const proxy = net.createServer((client) => {
  client.on('error', () => {});
  client.pause();
  client.once('readable', () => {});
  client.once('data', (first) => {
    client.pause();
    if (!isPgStartup(first)) return client.destroy();
    queue.push({ client, first });
    pump();
  });
  client.resume();
});
await new Promise((r) => proxy.listen(port, host, r));
// Linea que los tests esperan para saber que esta listo.
console.log(`PGLITE_READY ${host}:${port} data=${data}`);

async function shutdown() {
  try { proxy.close(); await server.stop(); await db.close(); } finally { process.exit(0); }
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
