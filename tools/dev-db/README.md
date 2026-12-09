# dev-db: PostgreSQL de desarrollo sin Docker (PGlite)

PostgreSQL real compilado a WASM ([PGlite](https://pglite.dev), Apache-2.0/PostgreSQL) expuesto por el
protocolo de Postgres en un puerto local, para que `psycopg`, Alembic y los tests se conecten como a
cualquier servidor. Incluye las extensiones `pg_trgm` y `btree_gist` que necesita el esquema.

```bash
cd tools/dev-db
npm install
node server.mjs                              # memoria, 127.0.0.1:5433 (se pierde al parar)
node server.mjs --data ./.pglite-data        # persistente en disco (carpeta ignorada por git)
node server.mjs --port 5434                  # otro puerto
```

Cadena de conexion de la API: `postgresql+psycopg://postgres:dev@127.0.0.1:5433/postgres` (cualquier
usuario/contrasena sirve: no hay autenticacion, por eso solo se permite escuchar en localhost).

## Validar el esquema de referencia (`db/`)

```bash
apps/api/.venv/bin/python tools/dev-db/apply_sql.py db/schema.sql db/seed.sql db/checks.sql
```

`apply_sql.py` ejecuta los scripts sentencia a sentencia, emula `\gset`/`\echo`/`\set` de `psql` y lista
**todos** los errores. Sobre una BD vacia debe terminar con `errores: 0` y 43 lineas `OK:`.

## Limites de PGlite (documentados, no se ocultan)

- Una sola conexion activa a la vez: las pruebas de concurrencia con `SELECT ... FOR UPDATE` entre
  transacciones simultaneas no son representativas. Para ellas, `TEST_DATABASE_URL=postgresql+psycopg://...`
  apunta los tests a un PostgreSQL 17 real.
- Sin autenticacion ni TLS: solo para desarrollo local.
- Se identifica como PostgreSQL 19-dev; el esquema usa solo funciones de PostgreSQL 17.
