# ERP para PyME

> Estado: BORRADOR — planificación completa; backend de la fase A (núcleo y maestros) construido.

ERP web, en español, para una PyME de comercio y distribución: ventas, compras, inventario y, en fases posteriores, contabilidad, tesorería, RRHH y CRM. Restricción del usuario: todo debe ser gratuito (código abierto o plan gratuito; ADR-025).

Este repositorio contiene la documentación de planificación, el esquema de base de datos, un prototipo de interfaz y el backend de la fase A (`apps/api`). Los documentos siguen en borrador y pendientes de revisión del usuario.

## Estado

| Área | Estado |
|---|---|
| Requisitos, arquitectura, API, decisiones, plan, modelo de datos y diseño | Borrador (v0.1, 2026-12-08) |
| Revisión de coherencia entre documentos | Hecha: 39 puntos, 29 bloquean el MVP (`docs/08-revision-coherencia.md`). Decisiones del grupo A tomadas el 2026-12-08 (§5bis) y trasladadas a 01-05; los documentos siguen en borrador hasta que el usuario los apruebe |
| SQL (`db/schema.sql`, `db/seed.sql`, `db/checks.sql`) | **Validado con PostgreSQL real en WASM (PGlite, `tools/dev-db`)**: sin errores, `checks.sql` 43 `OK:` y 0 `FAIL` (una errata corregida en `checks.sql`, `docs/06` §12). Pendiente repetirlo en PostgreSQL 17 con Docker |
| Backend (`apps/api`) | **Fase A hecha**: nucleo (auth, RBAC, empresa, series, auditoria) y maestros, con tests contra PostgreSQL real. Ver `apps/api/README.md`. Faltan inventario, ventas, compras y tesoreria (S3 a S6) |
| Frontend, CI y despliegue | En curso (frontend) / no iniciados (CI, despliegue) |

## Documentos

| Archivo | Contenido |
|---|---|
| [`docs/01-requisitos.md`](docs/01-requisitos.md) | Visión, alcance, roles y matriz de permisos, requisitos funcionales y no funcionales, fases y MVP, glosario y preguntas abiertas |
| [`docs/02-arquitectura.md`](docs/02-arquitectura.md) | Stack, monolito modular, estructura del monorepo, seguridad, patrones de dominio, despliegue gratuito y riesgos |
| [`docs/03-api.md`](docs/03-api.md) | Contratos de la API REST (`/api/v1`) por módulo, con permisos y errores |
| [`docs/04-decisiones.md`](docs/04-decisiones.md) | Registro de decisiones (ADR-001 a 026); las marcadas ⚠ son difíciles de revertir |
| [`docs/05-plan-desarrollo.md`](docs/05-plan-desarrollo.md) | Sprints S0 a S7 del MVP, fases 2 a 4, ruta crítica y decisiones previas al sprint 0 |
| [`docs/06-modelo-datos.md`](docs/06-modelo-datos.md) | Modelo de datos documentado, índices, tamaño frente a 1 GB, backups e incoherencias del esquema |
| [`docs/07-diseno-ui.md`](docs/07-diseno-ui.md) | Sistema de diseño, navegación, componentes, wireframes del MVP, atajos y responsive |
| [`docs/08-revision-coherencia.md`](docs/08-revision-coherencia.md) | Incoherencias y decisiones pendientes consolidadas, trazabilidad RF → API → tabla → pantalla y cambios aplicados |
| [`db/schema.sql`](db/schema.sql) | Esquema PostgreSQL 17 (64 tablas, triggers de inmutabilidad, vistas de integridad) |
| [`db/seed.sql`](db/seed.sql) | Datos demo: dos empresas, ocho roles, usuarios ficticios, maestros y documentos de ejemplo |
| [`db/checks.sql`](db/checks.sql) | Comprobaciones del esquema y la semilla (pruebas negativas, integridad, kardex, antigüedad) |
| [`db/docker-compose.yml`](db/docker-compose.yml) | PostgreSQL 17 local que aplica el esquema y la semilla al crear el volumen |
| [`design/tokens.css`](design/tokens.css) | Tokens de diseño (colores, tipografía, espaciado) |
| [`design/prototipo.html`](design/prototipo.html) | Prototipo estático: shell, dashboard y editor de factura |

Orden de lectura recomendado: 01, 08 (para decidir), 02, 04, 05, y después 03, 06 y 07.

## Stack previsto

Propuesto en `docs/02-arquitectura.md`; no está decidido hasta que el usuario lo apruebe (ADR-002).

- Frontend: React 19, TypeScript, Vite, Mantine, TanStack Query, cliente generado con Orval.
- Backend: Python 3.13, FastAPI, SQLAlchemy 2, Alembic, WeasyPrint para PDF.
- Base de datos: PostgreSQL 17.
- Despliegue gratuito: Vercel (SPA), Render (API en Docker), Neon (base de datos), copias de seguridad con GitHub Actions.

## Abrir el prototipo

No necesita servidor ni dependencias. Desde la raíz del proyecto:

```bash
xdg-open design/prototipo.html
```

O abre el archivo con el navegador. Muestra el shell, el dashboard y el editor de factura. `Ctrl+K` abre una paleta de ejemplo y hay conmutadores de tema claro/oscuro y de densidad. Usa datos ficticios y no llama a ninguna API.

## Base de datos de desarrollo sin Docker (PGlite)

`tools/dev-db` arranca PostgreSQL real en WASM con `pg_trgm` y `btree_gist` (ver `tools/dev-db/README.md`):

```bash
cd tools/dev-db && npm install && node server.mjs            # 127.0.0.1:5433
apps/api/.venv/bin/python tools/dev-db/apply_sql.py db/schema.sql db/seed.sql db/checks.sql   # validar el SQL de referencia
```

La API (`apps/api`) se levanta con Alembic + `seed-dev`; instrucciones en `apps/api/README.md`.

## Levantar y validar la base de datos con Docker

Requisitos: Docker con Compose.

El SQL se ha validado con PGlite (ver arriba); esta ruta con Docker aún no se ha probado (el entorno de desarrollo no tiene Docker ni `psql`).

```bash
cd db
docker compose up -d                       # crea la BD, aplica 01-schema.sql, 02-seed.sql y 03-app-login.sh
docker compose logs postgres | tail -n 30  # no debe aparecer 'ERROR'
docker compose exec -T postgres psql -U erp_owner -d erp -f - < checks.sql
docker compose down -v                     # borra contenedor y volumen
```

Resultado esperado de `checks.sql` (según `docs/06-modelo-datos.md` §13): 64 tablas, 24 avisos `OK:` y ninguno `FAIL`, vistas de integridad con 0 filas, kardex del portátil con coste medio final 528,823529 y saldo 17, y antigüedad de saldos con `C-00001 = 2399.02` y `C-00002 = 580.80`.

Notas:
- Los scripts de inicio solo se ejecutan al crear el volumen. Para repetir, usa `docker compose down -v` primero.
- El puerto 5432 se publica solo en `127.0.0.1`.
- Las contraseñas del compose (`erp_owner_dev_only`, `erp_app_dev_only`) son solo de desarrollo; se sustituyen con las variables `POSTGRES_PASSWORD` y `ERP_APP_PASSWORD`. Los usuarios y hashes del seed son ficticios.

## Variables de entorno

El backend tiene su `.env.example` en `apps/api/.env.example` (variables de `docs/02-arquitectura.md` §11.3). Para la base de datos local solo se usan `POSTGRES_PASSWORD` y `ERP_APP_PASSWORD` (opcionales).

## Siguientes pasos

1. Hecho: decisiones del grupo A (`docs/08-revision-coherencia.md` §5bis) trasladadas a los documentos 01 a 05. Quedan los grupos B y C.
2. Hecho: validación del SQL con PGlite. Pendiente repetirla con PostgreSQL 17 (Docker).
3. Revisar y aprobar los documentos (`APROBADO — <fecha>`).
4. Escribir los criterios de aceptación (Dado/Cuando/Entonces) de Núcleo y Maestros (tareas S0.10 y S1.12 del plan).
5. Empezar el sprint S0 del plan (`docs/05-plan-desarrollo.md`): sistema de diseño, monorepo, CI, base del backend y del frontend, y despliegue de prueba.
