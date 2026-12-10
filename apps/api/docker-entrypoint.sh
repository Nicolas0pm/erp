#!/bin/sh
# Arranque de la API en contenedor.
#  1) (opcional) aplica migraciones con DATABASE_URL_DIRECT (rol propietario, sin pooler).
#  2) lanza uvicorn con la factory, escuchando en $PORT (lo fija Render).
# RUN_MIGRATIONS=false desactiva el paso 1 (migraciones desde GitHub Actions o a mano).
# Render Free no tiene "pre-deploy command"; con una sola instancia no hay carreras entre migraciones.
set -eu

if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
  : "${DATABASE_URL_DIRECT:?DATABASE_URL_DIRECT es obligatoria para aplicar migraciones}"
  echo "[entrypoint] alembic upgrade head"
  alembic upgrade head
fi

# exec: uvicorn pasa a ser PID 1 y recibe SIGTERM (apagado ordenado, hasta 25 s).
# Un solo proceso: el limitador de intentos es en memoria y Render Free solo tiene 512 MB.
exec uvicorn --factory erp.main:create_app \
  --host 0.0.0.0 --port "${PORT:-8000}" \
  --no-access-log --no-server-header --no-proxy-headers \
  --timeout-graceful-shutdown 25
