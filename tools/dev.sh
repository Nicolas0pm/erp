#!/usr/bin/env bash
# Entorno de desarrollo en un comando: PGlite (:5433, persistente) -> migraciones -> seed -> API (:8000).
# Uso: tools/dev.sh [start|stop|status|logs]   (por defecto start). Logs en tools/dev-db/*.log
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DB="$ROOT/tools/dev-db"; API="$ROOT/apps/api"; PY="$API/.venv/bin/python"
PORT_DB=5433; PORT_API=8000

wait_port() { for _ in $(seq 1 60); do (echo >/dev/tcp/127.0.0.1/$1) 2>/dev/null && return 0; sleep 1; done; echo "timeout esperando :$1" >&2; return 1; }
stop() {
  for n in api db; do
    f="$DB/$n.pid"; [ -f "$f" ] && kill "$(cat "$f")" 2>/dev/null || true; rm -f "$f"
  done
}
case "${1:-start}" in
  stop) stop; echo "parado"; exit 0 ;;
  logs) tail -n 40 "$DB/db.log" "$DB/api.log"; exit 0 ;;
  status) for n in db api; do [ -f "$DB/$n.pid" ] && kill -0 "$(cat "$DB/$n.pid")" 2>/dev/null && echo "$n: en marcha" || echo "$n: parado"; done; exit 0 ;;
esac
stop
[ -d "$DB/node_modules" ] || (cd "$DB" && npm install --no-audit --no-fund)
if [ ! -x "$PY" ]; then python3 -m venv "$API/.venv" && "$API/.venv/bin/pip" install -e "$API[dev]"; fi
[ -f "$API/.env" ] || cp "$API/.env.example" "$API/.env"

(cd "$DB" && setsid sh -c 'echo $$ >db.pid; exec node server.mjs --port '$PORT_DB' --data "'$DB'/.pglite-data"' >"$DB/db.log" 2>&1 </dev/null &)
wait_port $PORT_DB
cd "$API"
.venv/bin/alembic upgrade head 2>&1 | tail -n 2
.venv/bin/python -m erp.cli seed-dev
export DEMO_ENABLED="${DEMO_ENABLED:-true}"   # acceso demo de solo lectura (POST /auth/demo) + empresa "Vivero Los Andes"
.venv/bin/python -m erp.cli seed-demo >/dev/null 2>&1 || echo "aviso: seed-demo fallo (ver python -m erp.cli seed-demo)" >&2
(setsid sh -c 'echo $$ >"'$DB'/api.pid"; exec .venv/bin/uvicorn --factory erp.main:create_app --host 127.0.0.1 --port '$PORT_API' --no-proxy-headers' >"$DB/api.log" 2>&1 </dev/null &)
wait_port $PORT_API
echo "BD  : postgresql://127.0.0.1:$PORT_DB (datos en tools/dev-db/.pglite-data)"
echo "API : http://127.0.0.1:$PORT_API/api/v1/health  (docs: /api/v1/docs)"
