# API del ERP (FastAPI + SQLAlchemy 2 + PostgreSQL)

Fases A y B del backend: nucleo (auth, usuarios, roles/permisos, empresa, ajustes, ejercicios, series, auditoria),
maestros (terceros, productos, categorias, unidades, impuestos, monedas, condiciones y metodos de pago),
almacenes, **inventario** (stock, movimientos inmutables, kardex, coste medio, ajustes), **compras** (ordenes, recepciones,
facturas de proveedor) y **tesoreria minima** (pagos a proveedor). Contrato: `docs/03-api.md`; el contrato ejecutable es [`openapi.json`](openapi.json) (para Orval).

Stack (docs/02, ADR-002): Python 3.13+ (probado en 3.14), FastAPI con endpoints **sincronos**, SQLAlchemy 2
(sincrono, psycopg 3), Alembic, Pydantic v2, structlog, Argon2id (`argon2-cffi`). Todo gratuito y de codigo abierto.

## Puesta en marcha en un comando (desarrollo, sin Docker)

```bash
tools/dev.sh            # BD (PGlite persistente en tools/dev-db/.pglite-data) -> migraciones -> seed -> API en :8000
tools/dev.sh status | logs | stop
```

Logs en `tools/dev-db/db.log` y `api.log`. El servidor PGlite lleva delante un proxy que encola conexiones y
reconexiones (PGlite atiende una a la vez) y descarta lo que no sea protocolo Postgres. Con `DB_POOL_SIZE=0` la API
no retiene conexiones. Paso a paso manual:

```bash
# 1. PostgreSQL de desarrollo (PGlite, ver tools/dev-db/README.md). En otra terminal:
cd tools/dev-db && npm install && node server.mjs        # 127.0.0.1:5433, en memoria

# 2. API
cd apps/api
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
cp .env.example .env                                     # ajusta lo que necesites
.venv/bin/alembic upgrade head                           # crea el esquema (migracion 0001)
.venv/bin/python -m erp.cli seed-dev                     # 2 empresas, 8 usuarios, maestros demo
.venv/bin/uvicorn --factory erp.main:create_app --reload --port 8000
```

- Salud: `GET http://localhost:8000/api/v1/health` y `/api/v1/health/ready`.
- Documentacion interactiva: `http://localhost:8000/api/v1/docs` (si `EXPOSE_OPENAPI=true`).
- Con PGlite en memoria, la BD se pierde al parar el servidor: repite `alembic upgrade head` y `seed-dev`.
  Para conservarla: `node server.mjs --data ./.pglite-data`.
- **Credenciales de desarrollo**: usuario `admin@demo.erp.local` (y `gerente@`, `ventas@`, `compras@`,
  `almacen@`, `contabilidad@`, `rrhh@`, `empleado@demo.erp.local`). La contrasena de TODOS los usuarios demo es el
  valor de `DEV_ADMIN_PASSWORD` de `.env.example` (solo desarrollo; `seed-dev` se niega a correr con
  `ENVIRONMENT=production`).

## Comandos

| Comando | Para que |
|---|---|
| `.venv/bin/python -m pytest` | Tests (arrancan su propio PGlite en un puerto libre; `TEST_DATABASE_URL` usa otro PostgreSQL) |
| `.venv/bin/ruff check . && .venv/bin/ruff format --check .` | Lint y formato |
| `.venv/bin/mypy src` | Tipos (strict) |
| `.venv/bin/python -m erp.cli export-openapi -o openapi.json` | Regenera `openapi.json` (un test falla si esta desactualizado) |
| `.venv/bin/python -m erp.cli create-admin` | Crea la empresa y el primer administrador (valido en `production`; ver docs/09 §9) |
| `.venv/bin/python -m erp.cli seed-demo` | Crea la empresa demo "Vivero Los Andes S.A.S." con ~6 meses de historial (idempotente, valido en `production`, solo DML). Con `DEMO_ENABLED=true` la API tambien la siembra al arrancar y habilita `POST /auth/demo` (solo lectura, sin credenciales; docs/03 §1.1, docs/09 §9.1) |
| `.venv/bin/python -m erp.cli sync-reference` | Re-sincroniza permisos y monedas (tambien se hace al arrancar) |
| `.venv/bin/alembic upgrade head` | Aplica migraciones (usa `DATABASE_URL_DIRECT`, o `DATABASE_URL`) |

Dependencias de runtime con versiones exactas: `requirements.lock` (lo usa el `Dockerfile`; ver docs/09 §13).

## Estructura

```
src/erp/
  main.py config.py cli.py
  shared/        money (impuestos), commercial (lineas/totales/vencimientos), events (domain_events), db, tenancy (filtro por empresa), audit (before_flush), security (sesion, CSRF, require()),
                 numbering, errors (Problem Details), pagination, csv_export, passwords, rate_limit, mailer
  modules/core/        auth, users, roles/permissions, company/settings/fiscal-years/series, audit-logs, health
  modules/masterdata/  partners (clientes/proveedores), products+categories, uoms/taxes/currencies/payment terms+methods
  modules/inventory/   almacenes, stock, movimientos, kardex, ajustes; public.py = unica via para mover stock
  modules/purchasing/  ordenes, recepciones, facturas de proveedor; public.py (pendiente de recibir)
  modules/treasury/    pagos a proveedor (cobros con ventas)
  modules/documents/   trazabilidad /documents/{type}/{id}/related
  seeds/         reference.py (permisos y monedas ISO), dev.py (datos de desarrollo)
migrations/      Alembic; 0001 (nucleo+maestros) y 0002 (inventario+compras+tesoreria) ejecutan migrations/sql/*.sql (bloques de db/schema.sql)
tests/           pytest contra PostgreSQL real (PGlite)
```

## Decisiones de implementacion a tener en cuenta

- **Una peticion = una transaccion.** `get_db` hace commit al terminar el endpoint, *antes* de enviar la respuesta
  (`Depends(..., scope="function")`), de modo que un fallo de commit es un 5xx y no un 200 perdido. Los servicios
  no hacen commit; la unica excepcion es el login fallido (el contador de intentos y su auditoria se confirman
  antes de devolver 401).
- **Multiempresa**: `TenantMixin` + filtro automatico en `do_orm_execute` (SELECT/UPDATE/DELETE) y asignacion de
  `company_id` en `before_flush`. Una consulta sobre un modelo multiempresa **sin empresa activa lanza
  `TenantContextMissing`** salvo `execution_options(skip_tenant=True)` (reservado a auth y sistema). El SQL crudo debe
  usar `tenant_sql()`. Las FKs compuestas de la BD son la tercera capa.
- **Auditoria** automatica en `before_flush` + INSERT directo en `after_flush` (misma transaccion). Campos
  sensibles enmascarados (`password_hash`, IBAN, logo). `audit.record()` para acciones explicitas.
- **Sesion**: cookie `erp_session` HttpOnly, SameSite=Lax, Path=/api (Secure con `COOKIE_SECURE=true`); en la BD solo
  el SHA-256 del token. CSRF por doble envio con valor ligado a la sesion (HMAC). Inactividad 30 min (por empresa) y
  tope absoluto de 12 h. 5 fallos -> bloqueo de 15 min; durante el bloqueo se responde `401 INVALID_CREDENTIALS` igual que ante una clave erronea (no se revela).
- **Decimales**: importes, tasas y cantidades son `string` en JSON; un `number` se rechaza (422).
- **Rutas**: todas declaran `require("...")`, `authenticated()` o `public`; el test `test_permissions.py` lo
  comprueba recorriendo el OpenAPI (sin sesion -> 401; sin permisos -> 403).

## Desviaciones respecto a docs/03 (a ratificar)

Ver la seccion de desviaciones del informe de la fase A y `docs/06-modelo-datos.md` §12 (puntos 19 a 22):
impuestos sin `code`, sin subida de imagen de producto, `POST /users` sin contrasena deja al usuario sin clave
(el admin genera el enlace con `POST /users/{id}/password-reset`).


## Fase B: inventario, compras y pagos (desviaciones y decisiones)

- **Movimientos de stock**: solo via `inventory.public` (`fn_record_stock_move` de la BD: coste medio por empresa, bloqueo
  ordenado, trigger de saldo negativo). No hay endpoint para crearlos. Cada movimiento emite `StockMoveRecorded`.
- **Eventos contables** (`domain_events`, misma transaccion): `SupplierInvoiceConfirmed/Cancelled`, `PaymentPosted/Cancelled`,
  `StockMoveRecorded`, `InventoryAdjustmentConfirmed` (payload autosuficiente, `schema_version` 1).
- **Ajustes**: `draft -> confirmed -> (aplicado)`; confirmar (permiso `inventory.adjustment.approve`) aprueba y aplica a la vez.
  Transferencias (RF-INV-008) son Fase 2: no estan.
- **RC-21**: `payment_allocations.sales_invoice_id` es `uuid` nullable SIN FK; la migracion de ventas (Fase C) crea la FK compuesta
  `(company_id, sales_invoice_id, partner_id) -> sales_invoices`. Los cobros (`inbound`) devuelven `422 DIRECTION_NOT_SUPPORTED` hasta entonces.
  Tambien llegan con ventas `stock_reservations` y `v_reservation_integrity` (`reserved` vale 0).
- **RC-22**: se mantiene la anulacion de facturas de proveedor confirmadas sin pagos (`INVOICE_HAS_PAYMENTS` si hay pagos).
- **RC-27**: `close` solo desde `confirmed`/`received_partial` (la UI no debe ofrecer "Cerrar" en `received`).
- **RC-28**: `purchase_orders.close_reason` anadido (tambien en `db/schema.sql`).
- **Numeracion de factura de proveedor al confirmar** (03 §5.3), no al crear como decia `db/schema.sql`: serie/ejercicio/numero son
  NULL en borrador (CHECK `(status='draft') = (number is null)`; `db/schema.sql` actualizado). Asi el borrador se puede `DELETE`ar sin huecos.
- Estados de pago efectivos: `overdue` se calcula con los vencimientos (no se guarda). Los filtros `pending`/`partial` lo excluyen.
- Stock list: solo hay fila donde existe saldo (`stock_levels`); el "pendiente de recibir" sin saldo se ve en `ProductOut.stock_summary`.
- `seed-dev` tambien crea datos demo de inventario/compras llamando a la API en proceso (`seeds/dev_ops.py`, idempotente).
