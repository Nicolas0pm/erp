#!/bin/sh
# Activa el login del rol de aplicacion (creado NOLOGIN por schema.sql) con una
# contrasena de desarrollo. En Neon/produccion el rol se gestiona desde la consola.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -v pw="$ERP_APP_PASSWORD" <<'EOSQL'
alter role erp_app login password :'pw';
EOSQL
