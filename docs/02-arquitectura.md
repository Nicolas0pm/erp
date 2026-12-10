> Estado: BORRADOR — pendiente de revisión del usuario

# ERP para PyME — Arquitectura

Versión 0.1 · 2026-12-08 · Fuente: `docs/01-requisitos.md` (v0.1, en BORRADOR)

Documentos relacionados: `03-api.md` (contratos), `04-decisiones.md` (ADRs), `05-plan-desarrollo.md` (plan).

---

## 1. Resumen

El ERP es un **monolito modular**: un backend en **Python 3.13 + FastAPI + SQLAlchemy 2 + Alembic** sobre **PostgreSQL**, y un frontend SPA en **React + TypeScript + Vite + Mantine**. El backend es la única pieza que habla con la base de datos. Cada módulo de negocio (Ventas, Compras, Inventario...) es un paquete Python con límites explícitos, y solo puede usar otros módulos a través de su interfaz pública (`public.py`). Una herramienta (`import-linter`) comprueba en CI que se respetan esos límites.

**Restricción del usuario (2026-12-08, ADR-025): todo debe ser gratuito** (código abierto o plan gratuito): librerías, CI, alojamiento, correo, backups y archivado. Una propuesta de pago se descarta o queda como plan B opcional.

Despliegue gratuito (aceptado solo para demo y uso personal, ADR-017): SPA en **Vercel** (Hobby), API en **Render** (Free, contenedor Docker), PostgreSQL en **Neon** (Free), copias de seguridad diarias con **GitHub Actions**. Vercel reenvía `/api/*` a Render, así que todo queda en el mismo origen (cookies de sesión first-party, sin CORS). La instalación local con `docker compose` es la otra forma de ejecutarlo a coste cero y no tiene ninguno de los límites de los planes gratuitos.

### 1.1 Supuestos de este documento

Supuestos indicados por quien encargó el diseño. Se registran como decisiones que el usuario debe revisar (ver `04-decisiones.md`):

| ID | Supuesto | ADR |
|---|---|---|
| SA-01 | Modelo de datos multiempresa desde el inicio: `company_id` en toda tabla de negocio. La interfaz de multiempresa llega en Fase 2 (RF-NUC-005). | ADR-007 |
| SA-02 | Normativa fiscal genérica: impuestos configurables (porcentaje, admite negativos para retenciones). Plan de cuentas con plantilla tipo PGC español (PYMES) que se puede cargar o sustituir. | ADR-018 |
| SA-03 | Numeración de facturas sin saltos por serie y ejercicio. | ADR-010 |
| SA-04 | Se admiten documentos con precios sin impuestos y con impuestos incluidos (indicador por documento). | ADR-012 |
| SA-05 | La contabilidad llega en Fase 2, pero desde el MVP se emiten y guardan los **eventos de dominio** que generarán los asientos. | ADR-013 |
| SA-06 | RGPD básico: minimización, control de acceso, sin datos personales en logs, exportación y anonimización de terceros en fases posteriores. | ADR-023 |

Supuestos propios del arquitecto:

| ID | Supuesto |
|---|---|
| SA-07 | Volumen según S-05 (20 usuarios concurrentes, 50.000 productos, 200.000 documentos al año). **No hay métricas reales**: las cifras de rendimiento se validarán con datos sintéticos (tarea de carga en el plan). |
| SA-08 | Una sola instancia del backend (los planes gratuitos no permiten más). El diseño no depende de esto, salvo el limitador de peticiones en memoria (ver §9). |
| SA-09 | RF-VEN-015 y RF-COM-011 (estado de cobro y pago, en el MVP) necesitan registrar cobros y pagos ya en Fase 1. Por eso Tesorería entra en el MVP **en versión mínima**: cobros y pagos con asignación a facturas, sin cuentas bancarias, conciliación ni asientos. En Fase 2 se amplía sin migrar datos (ADR-019). |
| SA-10 | El coste medio ponderado se calcula **por producto y empresa** (no por almacén). Las transferencias entre almacenes no cambian el coste (ADR-011). |
| SA-11 | La empresa activa se guarda en la sesión del servidor, no en una cabecera. Así funcionan los enlaces directos a PDF y CSV. Limitación: todas las pestañas del navegador comparten la empresa activa (ADR-006). |
| SA-12 | Clientes y proveedores son un único tercero (`partner`) con indicadores `is_customer` / `is_supplier`. La API los expone por separado (`/customers`, `/suppliers`) para respetar la matriz de permisos (ADR-020). |

---

## 2. Stack tecnológico

### 2.1 Frontend (React obligatorio)

| Pieza | Elección | Por qué (alternativa descartada) |
|---|---|---|
| Lenguaje y build | React 19 + TypeScript (strict) + Vite | Lo pide el usuario. Vite da arranque y HMR rápidos. Se descarta Next.js porque la app vive tras login, no necesita SSR y así el despliegue es un sitio estático. |
| Enrutado | React Router v7 (modo SPA/data) | El más conocido por los agentes. Los filtros de los listados se guardan en la URL con un hook `useListParams` validado con Zod. TanStack Router tiene search params tipados, pero se descarta porque hay menos experiencia con él. |
| Librería UI | Mantine (última estable) + `@mantine/dates`, `@mantine/notifications`, `@mantine/modals`, `@mantine/charts`, `@mantine/spotlight` (paleta de comandos), `@mantine/hooks`; `@tabler/icons-react` (iconos); `@fontsource-variable/inter` (fuente autoalojada) | Muy completa para aplicaciones de gestión (formularios, fechas, modales, notificaciones, gráficos, paleta de comandos), accesible y sin Tailwind. Todas las piezas son de código abierto (RC-18; las asume `07-diseno-ui.md` y el prototipo). Se descartan MUI (pesada, y su DataGrid avanzado es de pago), Ant Design (más pesada y con estilo propio difícil de cambiar) y shadcn/ui (hay que montar mucho a mano). |
| Estado de servidor | TanStack Query v5 | Caché, reintentos, invalidación y estados de carga. Hace falta para avisar mientras el servidor "despierta" (cold start). |
| Cliente API | **Orval** a partir del OpenAPI de FastAPI: genera tipos TS, hooks de TanStack Query y esquemas Zod | Una sola fuente de verdad para el contrato (ADR-005). Se descarta escribir el cliente a mano porque se desincroniza. |
| Estado de cliente | Sin store global. URL (filtros) + TanStack Query (datos) + un contexto `SessionContext` (usuario, empresa activa, permisos, formatos) | KISS: Redux o Zustand no aportan nada con este reparto. |
| Formularios | React Hook Form + Zod (`@hookform/resolvers`) | Va bien con formularios grandes y líneas dinámicas (`useFieldArray`). Zod se reutiliza desde lo generado por Orval. La validación definitiva siempre la hace el servidor. |
| Tablas | TanStack Table v8 (headless) renderizada con componentes Mantine: `DataTable` (listados con paginación, orden y filtros en servidor) y `LinesEditor` (rejilla editable de líneas de documento) | Control total del teclado y la accesibilidad (RNF-ACC-002). Se descarta AG Grid Community (pesada y con estilo propio) y mantine-react-table (depende del ritmo de versiones de Mantine). |
| Decimales | `big.js` para calcular totales provisionales en pantalla | Los importes viajan como **string** y el servidor es quien manda en los cálculos. Nunca se usa `number` para dinero. |
| Fechas | `dayjs` + plugins `utc`/`timezone` (es lo que usa Mantine Dates) | Para mostrar fechas en la zona horaria de la empresa (RNF-I18N-004). |
| i18n | `i18next` + `react-i18next`, un namespace por módulo; formato con `Intl` | RNF-I18N-001/002. |
| Tests | Vitest + Testing Library + MSW (unitarios y componentes); Playwright (E2E de los flujos 6.1 y 6.2) | Estándar del ecosistema Vite. Playwright funciona en CI gratuita. |
| Calidad | ESLint (flat config, `jsx-a11y`), Prettier, `tsc --noEmit` | RNF-ACC. |

### 2.2 Backend (elección libre)

**Elección: Python 3.13 + FastAPI** (ADR-002). Motivos:
- `Decimal` nativo y exacto, sin librerías externas para el dinero (RNF-AUD-003). En Node haría falta `decimal.js` en todas partes y es fácil equivocarse.
- Pydantic v2 valida las entradas y genera OpenAPI de forma automática, y de ahí sale el cliente TS (ADR-005).
- SQLAlchemy 2 + Alembic es la combinación más madura para un modelo relacional complejo con transacciones, bloqueos (`SELECT ... FOR UPDATE`), control de versiones optimista y eventos de sesión, que es lo que necesita la auditoría automática.
- Consume poca memoria en el plan gratuito (512 MB) y WeasyPrint genera PDF de calidad desde HTML.
- Encaja con el agente `backend-dev` (Python/FastAPI).

Alternativas descartadas: **NestJS + Prisma/Drizzle** (tendría TS en ambos lados, pero el manejo de decimales es más frágil y lo que se gana en tipos compartidos ya lo da Orval) y **Django + DRF** (tiene admin y ORM maduros, pero su capa de serialización es más verbosa, el OpenAPI es menos preciso y el admin no se usaría porque el frontend es React).

| Pieza | Elección | Notas |
|---|---|---|
| Framework | FastAPI con endpoints **síncronos** (`def`) | FastAPI los ejecuta en un pool de hilos. Con SQLAlchemy síncrono se evitan los problemas de lazy-loading en async. Sobra para 20 usuarios. |
| ORM | SQLAlchemy 2.0 (estilo tipado `Mapped[]`), driver **psycopg 3** | `version_id_col` para la concurrencia optimista. `with_loader_criteria` para el filtro por empresa. |
| Migraciones | Alembic, una sola línea de revisiones y nombres con fecha | RNF-DEP-004. Las migraciones de datos (plantillas, permisos) son idempotentes. |
| Validación | Pydantic v2 | Los errores se traducen a Problem Details con códigos (§6.5). |
| Hash de contraseñas | `argon2-cffi` (Argon2id) | RNF-SEG-001. |
| PDF | WeasyPrint + plantillas Jinja2 (HTML/CSS) | ADR-016. Chromium/Playwright se descarta porque no cabe en 512 MB. |
| Correo | `smtplib` con SMTP configurable (Brevo o Resend en plan gratuito). En local, Mailpit | Si no hay SMTP configurado, el admin puede generar el enlace de restablecimiento y entregarlo a mano. |
| Jobs y colas | Sin broker. Tabla `jobs` en PostgreSQL con un worker en un hilo del mismo proceso (`SELECT ... FOR UPDATE SKIP LOCKED`). Las tareas programadas se lanzan con un cron de GitHub Actions contra un endpoint interno protegido | ADR-015. En el MVP casi no se usa: el correo de recuperación y nada más. |
| Logs | `structlog` en JSON a stdout, con `request_id` | RNF-DEP-006. |
| Errores (opcional) | Sentry, plan gratuito, en backend y frontend | Se activa por variable de entorno. |
| Tests | pytest, `httpx`/TestClient, `factory_boy`, PostgreSQL real (servicio de GitHub Actions o `testcontainers` en local). Cobertura con `pytest-cov` | **Nunca SQLite en tests**: los bloqueos, las restricciones y los triggers tienen que ser los de PostgreSQL. |
| Calidad | `uv` (dependencias), Ruff (lint y formato), mypy (strict en `shared/` y servicios), `import-linter` (límites entre módulos) | |

### 2.3 Base de datos

**PostgreSQL 17** (o 18 si el proveedor lo ofrece estable; la misma versión en local y en producción). Se usan: `NUMERIC` para dinero y cantidades, `DATE` para fechas de documento, `timestamptz` (UTC) para instantes, `jsonb` para auditoría y eventos, triggers para reforzar la inmutabilidad y FKs compuestas `(company_id, id)` para el aislamiento entre empresas (ADR-007).

---

## 3. Arquitectura de alto nivel

### 3.1 Componentes y despliegue

```mermaid
flowchart LR
  subgraph Navegador
    SPA["SPA React<br/>(Mantine, TanStack Query)"]
  end
  subgraph Vercel["Vercel (Hobby)"]
    STATIC["Ficheros estáticos SPA"]
    RW["Rewrite /api/* → Render"]
  end
  subgraph Render["Render Free (Docker, 512 MB)"]
    API["FastAPI (monolito modular)<br/>uvicorn"]
    WK["Worker de jobs<br/>(hilo del mismo proceso)"]
  end
  subgraph Neon["Neon Free"]
    PG[("PostgreSQL")]
  end
  subgraph GH["GitHub"]
    CI["Actions: CI, migraciones,<br/>backup nocturno, cron"]
    ART[("Backups cifrados<br/>(artifacts / Backblaze B2)")]
  end
  SMTP["SMTP gratuito<br/>(Brevo / Resend)"]
  S3[("Almacén de objetos S3<br/>(Cloudflare R2/B2) — Fase 2")]

  SPA -->|HTTPS, mismo origen| STATIC
  SPA -->|/api/v1/*| RW --> API
  API --> PG
  WK --> PG
  WK --> SMTP
  API -.->|adjuntos, Fase 2| S3
  CI -->|alembic upgrade| PG
  CI -->|deploy hook| API
  CI -->|pg_dump cifrado| ART
```

### 3.2 Estilo: monolito modular

- **Un despliegue y una base de datos**. Cada módulo tiene sus tablas (cada tabla pertenece a un solo módulo) y su interfaz pública.
- **Regla de dependencias**: un módulo solo importa `erp.modules.<otro>.public` (funciones de servicio y DTOs) y `erp.shared`. Nunca importa modelos ni repositorios de otro módulo. Las **lecturas** de informes y dashboard son la excepción: el módulo `reporting` puede leer tablas de otros módulos con SQL de solo lectura, pero no escribir.
- **Comunicación síncrona en la misma transacción**. Ejemplo: al validar un albarán, Ventas llama a `inventory.public.issue_stock(...)` dentro de la misma transacción, así todo es atómico (RNF-AUD-002).
- **Eventos de dominio** (ADR-013): los servicios publican eventos (`SalesInvoiceConfirmed`...) en un bus en proceso y además los guardan en la tabla `domain_events` en la misma transacción. Los consumidores (Contabilidad en Fase 2, Notificaciones en Fase 3) se suscriben sin que el emisor los conozca. Así Ventas no depende de Contabilidad.

### 3.3 Módulos (bounded contexts) y dependencias

| Módulo | Responsabilidad | Fase | Depende de |
|---|---|---|---|
| `core` | Identidad y sesiones, usuarios, empresas, ajustes, RBAC, auditoría, numeración, ejercicios fiscales, eventos, jobs, PDF/correo (infraestructura), adjuntos (F2), notificaciones (F3) | 1 | `shared` |
| `masterdata` | Terceros (clientes/proveedores), productos, categorías, unidades, impuestos, monedas y tipos de cambio, condiciones y métodos de pago, tarifas (F2) | 1 | core |
| `inventory` | Almacenes, movimientos de stock, saldos, reservas, coste medio, ajustes, kardex, transferencias (F2), ubicaciones (F2), inventario físico (F3) | 1 | core, masterdata |
| `sales` | Presupuestos, pedidos, albaranes, facturas y rectificativas de venta, PDF de venta, devoluciones (F2) | 1 | core, masterdata, inventory, treasury (consulta de saldo pendiente) |
| `purchasing` | Órdenes, recepciones, facturas de proveedor, solicitudes (F2), devoluciones (F2), tres vías (F2) | 1 | core, masterdata, inventory |
| `treasury` | Cobros y pagos con asignación a facturas (F1 mínimo); cuentas bancarias, extractos, conciliación, vencimientos y antigüedad (F2) | 1 (mín.) / 2 | core, masterdata. **No depende** de sales ni de purchasing: actualiza el pendiente de cada factura a través de un puerto `PayableDocument` que Ventas y Compras registran |
| `reporting` | Dashboard, KPIs e informes (solo lectura) | 1 | lee todas (solo lectura) |
| `accounting` | Plan de cuentas, ejercicios y periodos, asientos, libros, balances, impuestos, cierres | 2 | core, masterdata; consume eventos |
| `hr` | Empleados, departamentos, ausencias, nómina básica | 3 | core |
| `crm` | Leads, oportunidades, embudo, actividades | 3 | core, masterdata, sales.public (crear presupuesto) |
| `projects` | Proyectos, tareas, partes de horas, facturación de horas | 4 | core, masterdata, hr.public, sales.public |

```mermaid
flowchart TD
  shared[shared]
  core[core] --> shared
  masterdata[masterdata] --> core
  inventory[inventory] --> masterdata
  treasury[treasury] --> masterdata
  sales[sales] --> inventory
  sales --> treasury
  purchasing[purchasing] --> inventory
  purchasing --> treasury
  reporting[reporting] -. lectura .-> sales
  reporting -. lectura .-> purchasing
  reporting -. lectura .-> inventory
  reporting -. lectura .-> treasury
  accounting[accounting F2] --> masterdata
  accounting -. eventos .-> sales
  accounting -. eventos .-> purchasing
  accounting -. eventos .-> treasury
  accounting -. eventos .-> inventory
  hr[hr F3] --> core
  crm[crm F3] --> sales
  projects[projects F4] --> sales
  projects --> hr
```

Las flechas continuas son dependencias de código. Las punteadas son lecturas o suscripciones a eventos que no crean dependencia del emisor hacia el consumidor. Está prohibido crear dependencias circulares y `import-linter` lo comprueba en CI.

**Integración Ventas/Compras con Tesorería sin ciclo**: `treasury` define el protocolo `PayableDocumentPort` (obtener pendiente, aplicar o revertir asignación). `sales` y `purchasing` registran sus implementaciones al arrancar. Ventas solo usa `treasury.public` para consultas (p. ej. el estado de cobro en el listado).

### 3.4 Capas dentro de cada módulo

```
modules/<módulo>/
  api.py          # Routers FastAPI: HTTP <-> DTO; comprueba permisos (dependencias)
  schemas.py      # Pydantic: requests/responses (fuente del OpenAPI)
  service.py      # Casos de uso; abre/usa la transacción; reglas de negocio; publica eventos
  models.py       # SQLAlchemy (solo uso interno del módulo)
  repository.py   # Consultas complejas/listados (opcional; consultas simples en el servicio)
  public.py       # Interfaz para otros módulos (funciones + DTOs inmutables)
  events.py       # Eventos de dominio que emite (dataclasses)
  permissions.py  # Códigos de permiso del módulo (se siembran en BD)
  pdf/            # Plantillas Jinja2 (si aplica)
```

Una petición equivale a una transacción: la dependencia `get_uow()` abre la sesión, el servicio trabaja, se hace commit al final o rollback si hay excepción. Los servicios no hacen commit por su cuenta.

---

## 4. Estructura del monorepo

```
erp/
├── README.md                    # Instalación local en ≤5 comandos (RNF-DEP-002)
├── .env.example                 # Sin secretos reales (RNF-DEP-005)
├── docker-compose.yml           # postgres, api, web, mailpit (raíz; ver nota bajo el árbol)
├── db/                          # referencia del esquema, fuera de apps/ (RC-09)
│   ├── schema.sql  seed.sql  checks.sql   # esquema monolítico de referencia, datos base y comprobaciones
│   ├── docker-init/             # script de login del rol de aplicación
│   └── docker-compose.yml       # solo postgres, para probar el SQL de forma aislada
├── design/                      # prototipo.html y tokens.css (diseño UI, ver 07-diseno-ui.md)
├── Makefile                     # atajos: setup, dev, test, migrate, seed
├── docs/                        # requisitos, arquitectura, API, ADRs, plan, operación
│   └── operacion/               # backup-restauracion.md, despliegue.md (los escribe `despliegue`)
├── .github/workflows/
│   ├── ci.yml                   # lint, types, tests back/front, import-linter, build
│   ├── e2e.yml                  # Playwright con docker compose (en PR a main y nocturno)
│   ├── deploy.yml               # migraciones + deploy hook Render (main)
│   ├── backup.yml               # pg_dump nocturno cifrado + retención
│   └── cron.yml                 # tareas programadas (F2+)
├── apps/
│   ├── api/
│   │   ├── pyproject.toml  uv.lock  alembic.ini  Dockerfile
│   │   ├── migrations/versions/
│   │   ├── src/erp/
│   │   │   ├── main.py          # app factory, middlewares, routers
│   │   │   ├── config.py        # pydantic-settings (variables de entorno)
│   │   │   ├── shared/
│   │   │   │   ├── db.py        # engine, sesión, UoW, base declarativa, mixins
│   │   │   │   ├── tenancy.py   # contexto de empresa + filtro automático
│   │   │   │   ├── security.py  # sesión actual, require_permission()
│   │   │   │   ├── audit.py     # captura before_flush → audit_log
│   │   │   │   ├── events.py    # bus en proceso + persistencia domain_events
│   │   │   │   ├── money.py     # Decimal, redondeo, cálculo de impuestos
│   │   │   │   ├── numbering.py # asignación de números sin saltos
│   │   │   │   ├── errors.py    # excepciones de dominio → Problem Details
│   │   │   │   ├── pagination.py  filters.py  csv_export.py
│   │   │   │   ├── pdf.py  mailer.py  jobs.py  i18n.py
│   │   │   └── modules/
│   │   │       ├── core/ masterdata/ inventory/ sales/ purchasing/
│   │   │       ├── treasury/ reporting/
│   │   │       └── accounting/ hr/ crm/ projects/   # fases posteriores
│   │   ├── locales/es/          # textos de PDF y correos
│   │   ├── seeds/               # datos demo (RNF-DEP-004) y plantillas (PGC, impuestos)
│   │   └── tests/
│   │       ├── unit/            # money, numbering, coste medio...
│   │       ├── integration/<módulo>/
│   │       ├── tenancy/         # aislamiento por empresa (RNF-SEG-006)
│   │       └── flows/           # 6.1 y 6.2 a nivel API
│   └── web/
│       ├── package.json  vite.config.ts  vercel.json  orval.config.ts
│       ├── src/
│       │   ├── app/             # router, providers, layout, guards, ErrorBoundary
│       │   ├── api/
│       │   │   ├── generated/   # salida de Orval (no editar)
│       │   │   └── http.ts      # fetch mutator: CSRF, 401→login, Problem Details
│       │   ├── shared/
│       │   │   ├── components/  # DataTable, LinesEditor, MoneyInput, StatusBadge,
│       │   │   │                # DocumentActions, RelatedDocuments, PermissionGate,
│       │   │   │                # ConflictDialog, ServerWakeBanner
│       │   │   ├── hooks/       # useListParams, usePermissions, useCompanyFormat
│       │   │   └── lib/         # money.ts, dates.ts, format.ts
│       │   ├── i18n/locales/es/ # common.json, sales.json, ...
│       │   └── modules/
│       │       ├── auth/ dashboard/ settings/ masterdata/
│       │       ├── inventory/ sales/ purchasing/ treasury/ reports/
│       │       └── (accounting/ hr/ crm/ projects/)
│       └── e2e/                 # Playwright: flujo-venta.spec.ts, flujo-compra.spec.ts
└── pnpm-workspace.yaml          # solo apps/web (espacio para paquetes futuros)
```

**`db/` y el compose raíz (RC-09)**:
- `db/schema.sql` es la **referencia** del esquema. `db/docker-compose.yml` levanta solo PostgreSQL con ese SQL y sirve para validarlo (`checks.sql`) sin la aplicación.
- El `docker-compose.yml` de la raíz es el entorno de desarrollo completo. Su servicio `postgres` parte de una BD vacía y la deja en manos de Alembic; no monta `db/schema.sql` en `initdb.d`. Solo carga los datos de `db/seed.sql` (o `apps/api/seeds/`) cuando se pide con `make seed`.
- Los dos compose no se ejecutan a la vez en el mismo puerto (5432): se elige uno.

**Estrategia de esquema (RC-09)**: `db/schema.sql` es la referencia. Las migraciones Alembic se escriben por sprint (S0.5, S2.1, S3.1, S4.1, S5.1) y un test de CI compara `pg_dump --schema-only` de una BD migrada con una creada desde `schema.sql`; si difieren, falla. Cualquier cambio de esquema toca ambos.

---

## 5. Modelo de datos (alto nivel)

> El esquema SQL detallado lo diseña el agente `base-datos`. Aquí se fijan las entidades, las relaciones y las **reglas obligatorias**.

### 5.1 Reglas transversales del esquema

| # | Regla |
|---|---|
| R-01 | **Identificadores**: UUIDv7 generado por el backend (ordenado en el tiempo y bueno para índices). Los números de documento son aparte y visibles. |
| R-02 | **Multiempresa**: toda tabla de negocio tiene `company_id NOT NULL`. Tablas globales: `users`, `sessions`, `currencies` (catálogo ISO), `permissions` (catálogo) y plantillas. |
| R-03 | **FK compuestas**: cada tabla con empresa declara `UNIQUE (company_id, id)` y las FKs a otras tablas con empresa son `(company_id, x_id) → x(company_id, id)`. La base de datos impide así referencias cruzadas entre empresas. |
| R-04 | **Dinero**: `NUMERIC(19,4)` para importes; `NUMERIC(19,6)` para precios unitarios, costes unitarios y tipos de cambio; `NUMERIC(18,6)` para cantidades; `NUMERIC(9,4)` para porcentajes. Nunca `float`/`real`. |
| R-05 | **Moneda**: cada documento guarda `currency_code` y `exchange_rate` (1 en moneda base). Los importes del documento están en su moneda. Las cifras en moneda base que hagan falta (coste, eventos contables) se calculan y guardan al confirmar. |
| R-06 | **Fechas**: las fechas de negocio (fecha de factura, vencimiento, fecha de entrega) son `DATE` en el calendario de la empresa. Los instantes (`created_at`, `confirmed_at`, auditoría) son `timestamptz` en UTC. |
| R-07 | **Columnas comunes** en entidades editables: `created_at`, `created_by`, `updated_at`, `updated_by`, `version INTEGER NOT NULL` (concurrencia optimista, RNF-AUD-004). |
| R-08 | **Sin borrado** de maestros con documentos asociados (RF-MAE-013): FKs `ON DELETE RESTRICT` y `is_active` para desactivar. El borrado físico solo se permite en borradores no numerados y en maestros sin referencias. |
| R-09 | **Inmutabilidad reforzada en BD** con triggers que bloquean `UPDATE/DELETE` en: `stock_moves`, `audit_log`, `domain_events` (excepto las columnas de procesamiento) y en las cabeceras y líneas de facturas confirmadas (excepto `amount_residual`/`payment_status`). El rol de base de datos de la aplicación **no es propietario** de las tablas. |
| R-10 | **Instantáneas**: un documento confirmado guarda copia de los datos del tercero (nombre, NIF, dirección fiscal) y de los impuestos aplicados (nombre, tasa). Cambios posteriores en los maestros no alteran documentos emitidos. |
| R-11 | **Estados** como `TEXT` con `CHECK` (no ENUM de PostgreSQL, que es incómodo de migrar). Las transiciones válidas se controlan en el servicio. |
| R-12 | **Índices mínimos**: `(company_id, <campo de búsqueda>)` en listados; `(company_id, number)` único por tipo de documento; trigram (`pg_trgm`) en nombre y código de terceros y productos para la búsqueda `q`. |
| R-13 | **Unicidades por empresa**: código de cliente/proveedor, SKU, código de barras (si existe), código de almacén, `(supplier_id, supplier_invoice_number)` en facturas de proveedor confirmadas (RF-COM-008), `(series_id, fiscal_year_id, number)`. |
| R-14 | **Unicidad de NIF por empresa** (RF-MAE-003): según el ajuste de empresa `tax_id_uniqueness = warn | block`. Se valida en el servicio; con `block` también hay un índice único parcial. |

### 5.2 Entidades por módulo

**core**
- `Company` (razón social, NIF, dirección, logo [bytea ≤ 512 KB en MVP], moneda base, zona horaria, locale y formatos, ajustes de negocio en `CompanySettings` 1:1).
- `User` (email único global, hash, `is_active`, `failed_login_count`, `locked_until`, `last_login_at`). `UserCompanyMembership` (user ↔ company, `is_default`). `MembershipRole` (membership ↔ role).
- `Role` (por empresa; `is_system` para los predefinidos, que se pueden copiar pero no borrar). `RolePermission` (role ↔ código de permiso). `Permission` (catálogo global sembrado desde el código).
- `Session` (hash del token, user, empresa activa, `last_seen_at`, `expires_at`, IP, user-agent). `PasswordResetToken` (hash, user, `expires_at`, `used_at`).
- `FiscalYear` (código, inicio, fin, estado; en F2 Contabilidad cuelga los periodos de aquí).
- `DocumentSeries` (tipo de documento, prefijo, relleno, por defecto, activa). `DocumentSequence` (serie × ejercicio → `next_number`).
- `AuditLog` (append-only). `DomainEvent` (append-only + columnas de procesamiento). `Job`.
- F2: `Attachment` (metadatos; el binario va en el almacén de objetos). F3: `Notification`.

**masterdata**
- `Partner` (código, nombre o razón social, NIF, `is_customer`, `is_supplier`, condiciones y método de pago de cliente y de proveedor, moneda, límite de crédito, `salesperson_id` por defecto, `is_active`). `PartnerAddress` (tipo fiscal/entrega, varias). `PartnerContact`. `PartnerBankAccount` (IBAN, BIC).
- `ProductCategory` (árbol con `parent_id` y `path` materializado; profundidad ilimitada, mínimo 3 niveles). `Product` (SKU, nombre, descripción, tipo `storable|consumable|service`, categoría, unidad base, unidad de compra opcional, precio de venta, coste estándar inicial, código de barras, imagen [F1: URL o bytea pequeño], `is_active`). `ProductTax` (producto ↔ impuesto, ámbito venta/compra; varios por ámbito).
- `UomCategory` (magnitud) y `Uom` (categoría, `ratio` respecto a la unidad de referencia, precisión de redondeo). Las conversiones solo se permiten dentro de la misma categoría.
- `Tax` (nombre, tasa en % [puede ser negativa para retenciones], ámbito `sale|purchase`, `ledger_account_code` texto en F1 → FK a cuenta en F2, `valid_from`/`valid_to`, `is_active`).
- `Currency` (global ISO: código, símbolo, decimales). `CompanyCurrency` (activadas). `ExchangeRate` (empresa, moneda, fecha, tasa).
- `PaymentTerm` + `PaymentTermLine` (porcentaje, días, opción fin de mes). `PaymentMethod` (efectivo, transferencia, tarjeta, pagaré...).
- F2: `Pricelist`, `PricelistItem`, `ProductSupplier`. F4: atributos y variantes.

**inventory**
- `Warehouse` (código, nombre, dirección, `allow_negative_stock`).
- `StockMove` (**inmutable**: tipo `purchase_in|sale_out|adjustment_in|adjustment_out|transfer_out|transfer_in|customer_return_in|supplier_return_out`, producto, almacén, cantidad en unidad base (siempre positiva; el signo lo da el tipo), `unit_cost` y `total_value` en moneda base, fecha, `source_type` + `source_id` + `source_line_id`, usuario, `reversed_move_id` opcional).
- `StockLevel` (producto × almacén: `qty_on_hand`, `qty_reserved`): saldo materializado que se actualiza en la misma transacción que el movimiento.
- `ProductCost` (producto × empresa: `avg_cost`, `qty_total`).
- `StockReservation` (línea de pedido de venta × almacén, cantidad, estado).
- `InventoryAdjustment` + líneas (motivo obligatorio, estado `draft|confirmed|cancelled`).
- F2: `Location`, `StockTransfer` + líneas, `ReorderRule` (mín./máx.). F3: `PhysicalCount`. F4: `Lot`, `SerialNumber`.

**sales**
- `SalesQuote` + `SalesQuoteLine` (validez, estado, `prices_include_tax`, vendedor).
- `SalesOrder` + `SalesOrderLine` (`quote_id` origen, fecha prometida, almacén, estado; en la línea `qty_delivered`, `qty_invoiced` y `quote_line_id`).
- `SalesDelivery` + `SalesDeliveryLine` (`order_id`, almacén, estado `draft|validated|cancelled`; la línea guarda `order_line_id`).
- `SalesInvoice` + `SalesInvoiceLine` + `SalesInvoiceTax` (desglose) + `SalesInvoiceInstallment` (vencimientos). Tipo `invoice|credit_note`, `rectified_invoice_id`, motivo de rectificación, `amount_residual`, `payment_status`. La línea guarda `order_line_id` y `delivery_line_id` opcionales.
- F2: `SalesReturn` + líneas.

**purchasing**
- `PurchaseOrder` + `PurchaseOrderLine` (`qty_received`, `qty_invoiced`).
- `PurchaseReceipt` + `PurchaseReceiptLine` (`order_line_id`, `unit_cost`).
- `SupplierInvoice` + líneas + `SupplierInvoiceTax` + `SupplierInvoiceInstallment` (número interno por serie y `supplier_invoice_number`, `amount_residual`, `payment_status`).
- F2: `PurchaseRequest`, `SupplierReturn`, `ApprovalRequest` (genérico en core, ver §8.4).

**treasury** (F1 mínimo)
- `Payment` (dirección `inbound|outbound`, tercero, fecha, importe, moneda, método, referencia, estado `posted|cancelled`; `bank_account_id` nullable hasta F2).
- `PaymentAllocation` (pago ↔ documento a pagar: `document_type` `sales_invoice|supplier_invoice` + `document_id`, importe).
- F2: `BankAccount`, `BankStatement`, `BankStatementLine`, `Reconciliation`.

**accounting** (F2), **hr** (F3), **crm** (F3), **projects** (F4): entidades enumeradas en §12.

### 5.3 Relaciones principales (MVP)

```mermaid
erDiagram
  COMPANY ||--o{ PARTNER : tiene
  COMPANY ||--o{ PRODUCT : tiene
  COMPANY ||--o{ WAREHOUSE : tiene
  PARTNER ||--o{ PARTNER_ADDRESS : tiene
  PRODUCT }o--|| PRODUCT_CATEGORY : pertenece
  PRODUCT }o--|| UOM : "unidad base"
  PRODUCT }o--o{ TAX : "impuestos venta/compra"
  SALES_QUOTE ||--o{ SALES_ORDER : "convierte en"
  SALES_ORDER ||--o{ SALES_DELIVERY : "entregas parciales"
  SALES_ORDER ||--o{ SALES_INVOICE_LINE : "factura (líneas)"
  SALES_DELIVERY ||--o{ SALES_INVOICE_LINE : "factura (líneas)"
  SALES_INVOICE ||--o{ SALES_INVOICE : "rectificada por"
  PURCHASE_ORDER ||--o{ PURCHASE_RECEIPT : "recepciones parciales"
  PURCHASE_ORDER ||--o{ SUPPLIER_INVOICE_LINE : factura
  PURCHASE_RECEIPT ||--o{ SUPPLIER_INVOICE_LINE : factura
  SALES_DELIVERY ||--o{ STOCK_MOVE : origina
  PURCHASE_RECEIPT ||--o{ STOCK_MOVE : origina
  INVENTORY_ADJUSTMENT ||--o{ STOCK_MOVE : origina
  STOCK_MOVE }o--|| PRODUCT : de
  STOCK_MOVE }o--|| WAREHOUSE : en
  SALES_ORDER_LINE ||--o{ STOCK_RESERVATION : reserva
  PAYMENT ||--o{ PAYMENT_ALLOCATION : asigna
  PAYMENT_ALLOCATION }o--|| SALES_INVOICE : "cobra"
  PAYMENT_ALLOCATION }o--|| SUPPLIER_INVOICE : "paga"
```

Trazabilidad entre documentos (principio "un dato se introduce una vez"): cada línea destino guarda la FK a su línea origen. El backend expone `GET /api/v1/documents/{type}/{id}/related`, que reúne origen y destinos navegando esas FKs, y el frontend lo muestra en el panel "Documentos relacionados".

---

## 6. Convenciones de API

### 6.1 Generales
- REST + JSON en `/api/v1`. Recursos en plural y kebab-case, agrupados por módulo (`/api/v1/sales/invoices`). Los maestros y el núcleo cuelgan de la raíz (`/api/v1/customers`, `/api/v1/users`).
- **Acciones de negocio** como sub-recursos `POST`: `/sales/invoices/{id}/confirm`, `/cancel`, `/validate`. Nunca se cambia el estado con un `PATCH` sobre `status`.
- `GET` (leer), `POST` (crear o acción), `PATCH` (actualización parcial de borradores y maestros), `DELETE` (solo borradores y maestros sin referencias).
- **Versionado** en la URL (`/v1`). Los cambios compatibles (campos nuevos opcionales) no suben la versión. Los incompatibles crean `/v2` solo para el recurso afectado.
- OpenAPI en `/api/v1/openapi.json` (en producción solo para usuarios autenticados, o desactivado con `EXPOSE_OPENAPI=false`).

### 6.2 Tipos
- Importes, precios, cantidades, tasas y porcentajes se envían como **string decimal** (`"1234.50"`). El backend rechaza `number` en esos campos.
- Fechas `YYYY-MM-DD`; instantes ISO 8601 en UTC con `Z`.
- IDs como UUID en string. Enums como strings en inglés `snake_case` (`draft`, `confirmed`); la traducción se hace en el frontend.
- Las respuestas monetarias incluyen `currency_code`.

### 6.3 Paginación, orden, filtros y búsqueda (RNF-REN-004)
- `?page=1&page_size=50` (por defecto 25, **máximo 100**). Respuesta: `{ "items": [...], "total": 1234, "page": 1, "page_size": 50 }`. Paginación por offset, suficiente para el volumen S-05 con los índices de R-12.
- Orden: `?sort=-date,number` (el prefijo `-` es descendente). Cada endpoint publica en OpenAPI su lista blanca de campos ordenables.
- Filtros por igualdad con el nombre del campo (`status=confirmed&status=draft` es un OR dentro del campo), rangos con `_from`/`_to` (`date_from`, `total_from`) y búsqueda libre `q` (código, número, nombre).
- Exportación CSV: `GET <listado>/export?<mismos filtros>` → `text/csv; charset=utf-8` con BOM, separador `;` y decimales según el locale de la empresa. Es un streaming sin límite de página y requiere el permiso `<módulo>.<recurso>.export`.

### 6.4 Concurrencia (RNF-AUD-004)
- Toda entidad editable devuelve `version`. Los `PATCH` y las acciones de estado **deben** enviar `version` en el cuerpo. Si no coincide → `409 VERSION_CONFLICT`, con la versión actual en `detail`. El frontend muestra `ConflictDialog` (recargar o ver los cambios).

### 6.5 Errores: Problem Details (RFC 9457)
`Content-Type: application/problem+json`
```json
{
  "type": "https://erp.local/problems/validation-error",
  "title": "Datos no válidos",
  "status": 422,
  "code": "VALIDATION_ERROR",
  "detail": "Hay 2 errores en el formulario",
  "request_id": "01JF...",
  "errors": [
    { "field": "lines[2].quantity", "code": "MUST_BE_POSITIVE", "params": {} },
    { "field": "customer_id", "code": "PARTNER_INACTIVE", "params": {} }
  ]
}
```
- `title` y `detail` en español, generados en el backend como respaldo. El frontend traduce por `code` y `params`, y coloca cada error junto a su campo según `field` (RNF-ACC-004).

| HTTP | `code` típicos |
|---|---|
| 400 | `BAD_REQUEST`, `INVALID_FILTER`, `INVALID_SORT` |
| 401 | `NOT_AUTHENTICATED`, `SESSION_EXPIRED`, `INVALID_CREDENTIALS` |
| 403 | `PERMISSION_DENIED`, `CSRF_FAILED`, `COMPANY_NOT_ALLOWED` |
| 404 | `NOT_FOUND` (también para recursos de otra empresa: no se revela que existen) |
| 409 | `VERSION_CONFLICT`, `INVALID_STATE_TRANSITION`, `DUPLICATE`, `HAS_DEPENDENCIES`, `INSUFFICIENT_STOCK`, `DUPLICATE_SUPPLIER_INVOICE`, `AMOUNT_EXCEEDS_RESIDUAL`, `DATE_BEFORE_LAST_INVOICE`, `FISCAL_YEAR_CLOSED` |
| 413 | `PAYLOAD_TOO_LARGE` |
| 422 | `VALIDATION_ERROR` (con `errors[]`) |
| 429 | `TOO_MANY_ATTEMPTS` (con `Retry-After`). `ACCOUNT_LOCKED` ya no se emite (S5): la cuenta bloqueada responde `401 INVALID_CREDENTIALS` |
| 500 | `INTERNAL_ERROR` (sin detalles internos; solo `request_id`) |

### 6.6 Cabeceras
- Petición: cookie de sesión `erp_session`; `X-CSRF-Token` en métodos que mutan; `X-Request-ID` opcional.
- Respuesta: `X-Request-ID`, `Cache-Control: no-store` en todo `/api` (importante porque Vercel respeta las cabeceras de caché del origen).

---

## 7. Autenticación y seguridad

### 7.1 Sesiones (ADR-006)
- **Sesión en servidor** con token opaco aleatorio de 256 bits. En la BD solo se guarda su SHA-256. Cookie `erp_session`: `HttpOnly; Secure; SameSite=Lax; Path=/api`.
- **Mismo origen**: Vercel reescribe `/api/*` hacia Render, de modo que las cookies son first-party y no hace falta CORS. Así se evita el bloqueo de cookies de terceros en Safari. CORS queda desactivado salvo en local (`CORS_ORIGINS`).
- Caducidad por **inactividad de 30 min** (configurable por empresa, RNF-SEG-002), deslizante (`last_seen_at` se actualiza como máximo una vez por minuto), y **caducidad absoluta de 12 h**.
- Desactivar un usuario o cambiar su contraseña invalida todas sus sesiones.
- **CSRF**: además de `SameSite=Lax`, doble envío. Una cookie `erp_csrf` legible (no HttpOnly) cuyo valor se repite en la cabecera `X-CSRF-Token` en `POST/PATCH/PUT/DELETE`.
- **Bloqueo** (RF-NUC-001): 5 fallos consecutivos → `locked_until = now + 15 min` (configurable). Un login correcto pone el contador a cero. Durante el bloqueo se responde `401 INVALID_CREDENTIALS` (igual que clave errónea o email inexistente, sin revelar el bloqueo) aunque la contraseña sea correcta; el bloqueo es por cuenta y complementa el límite por IP (S5).
- **Limitación por IP** (RNF-SEG-008) en `/auth/login` y `/auth/password/forgot` (p. ej. 20/min por IP). Se cuenta en memoria porque hay una sola instancia (SA-08). La IP se toma de `X-Forwarded-For` solo a través de los proxies de confianza configurados.
- **Recuperación** (RF-NUC-010): token de 256 bits, hash en BD, caduca en 1 h y es de un solo uso. La respuesta es siempre `202` para no revelar si el email existe.
- **Contraseñas**: mínimo 10 caracteres y comprobación contra una lista local de contraseñas comunes. Argon2id. Nunca se escriben en logs ni en auditoría.
- **2FA TOTP** (F3, RF-NUC-011): flujo de login en dos pasos con `login_challenge`. El modelo de sesión ya admite un estado `pending_2fa`.

### 7.2 Autorización: RBAC (ADR-008)
- **Código de permiso** = `<módulo>.<recurso>.<acción>`, con acciones `view | create | edit | approve | cancel | export`. Ejemplos: `sales.invoice.approve` (confirmar factura), `inventory.adjustment.approve`, `core.user.edit`. "Confirmar" o "validar" corresponde a `approve`.
- Catálogo definido en `permissions.py` de cada módulo y sembrado en BD por migración. **Roles por empresa**: un usuario puede tener roles distintos en cada empresa (sección 3 de requisitos). Los roles predefinidos (Admin, Gerente, Ventas, Compras, Almacén, Contabilidad, RRHH, Empleado) se siembran al crear la empresa según la matriz y se pueden copiar como roles personalizados.
- **Comprobación en servidor en cada endpoint** (RNF-SEG-004): dependencia `require("sales.invoice.approve")`. Un test recorre las rutas de la app y falla si alguna (salvo una lista blanca: login, health...) no declara permiso.
- **Ámbito "solo lo propio"** (Empleado, F3): funciones de política en el servicio (`can_view_employee(user, employee)`), no permisos sueltos.
- **Frontend**: `/auth/me` devuelve la lista de permisos efectivos en la empresa activa. `PermissionGate` y `usePermissions()` ocultan o desactivan la interfaz, pero esto es solo cosmético.

### 7.3 Aislamiento multiempresa (ADR-007, RNF-SEG-006)
Tres capas de defensa más pruebas automáticas:
1. **Contexto**: la sesión lleva `active_company_id`, validado contra `UserCompanyMembership` en cada petición. Cambiar de empresa es un `POST /auth/session/company`.
2. **Filtro automático en el ORM**: los modelos con `TenantMixin` reciben un `with_loader_criteria(company_id == ctx.company_id)` en cada `SELECT` (evento `do_orm_execute`), y `company_id` se asigna solo al insertar. El SQL crudo (informes) tiene que usar el helper `tenant_sql()`, que exige ese parámetro.
3. **Base de datos**: FKs compuestas (R-03), que impiden referencias cruzadas entre empresas.
4. **Pruebas automáticas**: una suite de tests crea dos empresas y, para cada endpoint de listado o detalle, comprueba que la empresa B no ve nada de la A (404 o lista vacía).

Pendiente (F2, cuando la UI permita varias empresas): añadir **Row-Level Security** de PostgreSQL como cuarta capa (`SET LOCAL app.company_id`). Ver la decisión pendiente en ADR-007.

### 7.4 Otras medidas (RNF-SEG-005, OWASP Top 10)
- Inyección: solo consultas parametrizadas (ORM o `text()` con binds). El orden y los filtros se resuelven contra listas blancas.
- XSS: React escapa por defecto. Se prohíbe `dangerouslySetInnerHTML` (regla de lint). Cabeceras CSP en Vercel (`vercel.json`): `default-src 'self'`, `script-src 'self'` y `style-src 'self' 'unsafe-inline'` (RC-17: Mantine inyecta estilos en línea y un nonce no es viable con una SPA estática; riesgo bajo, solo afecta a estilos). Fuentes autoalojadas (`@fontsource-variable/inter`), sin CDN. Los PDF se generan con plantillas Jinja2 con autoescape.
- Control de acceso roto: permisos en cada endpoint y un 404 para recursos de otra empresa.
- Subidas (logo en F1, adjuntos en F2): lista blanca de tipos MIME comprobada por *magic bytes*, límite de tamaño, nombre generado por el servidor y descarga con `Content-Disposition: attachment`.
- Secretos solo en variables de entorno (RNF-SEG-007). `.env.example` sin valores reales. `gitleaks` en CI.
- Cabeceras: HSTS, `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors 'none'` (en `vercel.json` y en el middleware de la API).
- Dependencias: Dependabot y `pip-audit`/`pnpm audit` en CI.
- Antes de cada versión, `seguridad-pentest` revisa contra OWASP Top 10 y ASVS nivel 1.

---

## 8. Patrones de dominio

### 8.1 Auditoría (RF-NUC-008/009, RNF-AUD-001)
- Captura **automática** en el evento `before_flush` de SQLAlchemy para los modelos con `AuditMixin`. Por cada entidad creada, modificada o borrada se escribe un `AuditLog` con: `company_id`, `user_id`, `occurred_at`, `entity_type`, `entity_id`, `action` (`create|update|delete|state_change|confirm|cancel|login|login_failed|permission_change|...`), `changes` (`jsonb`: `{campo: [anterior, nuevo]}`), `request_id` e `ip`.
- Las líneas de documento se auditan con `parent_entity_type/id` para poder consultar "todo lo que pasó con la factura X".
- Las acciones de negocio registran además una entrada explícita (`action=confirm`, con el número asignado).
- Se escribe **en la misma transacción**: si la operación falla, tampoco queda auditoría falsa.
- Campos excluidos o enmascarados: hashes, tokens y (en F3) salario e IBAN de empleados (se registra `"***"` y que cambió).
- Inmutable: trigger y privilegios (el rol de la aplicación solo puede hacer `INSERT/SELECT`). No hay endpoints de edición ni de borrado.
- Retención (ADR-026, RC-11): **12 meses en la BD**. `audit_log` se particiona por mes (ver `06` §10.1). Lo anterior se exporta comprimido (y cifrado) a almacenamiento gratuito (artifacts de GitHub u otro) y se retira de la BD por partición, con un procedimiento de mantenimiento fuera de la aplicación. La consulta de auditoría de la aplicación cubre solo lo que está en la BD. Evita que la tabla más grande agote el 1 GB de Neon Free (RK-01).

### 8.2 Numeración de documentos (RF-NUC-006, ADR-010)
- `DocumentSeries` por empresa y tipo de documento (`sales_quote`, `sales_order`, `sales_delivery`, `sales_invoice`, `sales_credit_note`, `purchase_order`, `purchase_receipt`, `supplier_invoice`, `inventory_adjustment`, ...). Formato `{prefijo}-{año}-{número con relleno}` → `FV-2026-0001`.
- `DocumentSequence(series_id, fiscal_year_id, next_number)`: se asigna con `SELECT ... FOR UPDATE` sobre la fila de la secuencia **dentro de la transacción** que confirma el documento. Si la transacción falla, el número no se consume. Resultado: sin saltos y sin duplicados (con restricción única de respaldo).
- **Cuándo se numera**:
  - Facturas de venta y rectificativas: **solo al confirmar**. Los borradores no tienen número (se muestran como "Borrador") y se pueden borrar.
  - Resto de documentos: al crear. Esos documentos nunca se borran, solo se anulan, así que tampoco hay saltos.
- Regla fiscal adicional en facturas de venta: la fecha de una factura confirmada no puede ser anterior a la de la última confirmada de su serie y ejercicio (`409 DATE_BEFORE_LAST_INVOICE`). El ejercicio se decide por la fecha del documento.
- La serialización por fila de secuencia limita a una confirmación concurrente por serie. Con 20 usuarios es aceptable.

### 8.3 Inventario: movimientos inmutables y coste medio (ADR-011)
- **Única forma de cambiar stock**: `inventory.public` (`issue_stock`, `receive_stock`, `adjust_stock`, `reserve`, `release`). Cada llamada, dentro de la transacción del llamante:
  1. Bloquea `StockLevel(producto, almacén)` y `ProductCost(producto)` con `FOR UPDATE`, siempre en orden de `product_id` para evitar interbloqueos.
  2. Comprueba el stock negativo: si el almacén no tiene `allow_negative_stock`, `qty_on_hand - qty < 0` → `409 INSUFFICIENT_STOCK` con el detalle por línea (RF-INV-012).
  3. Inserta `StockMove` (inmutable) con `unit_cost` y `total_value`.
  4. Actualiza `StockLevel` y `ProductCost`.
- **Coste medio ponderado (por empresa)** (RF-INV-009):
  - Entrada con coste `c` y cantidad `q`: si `qty_total > 0`, `avg = (qty_total·avg + q·c) / (qty_total + q)`; si `qty_total ≤ 0`, `avg = c`. Después `qty_total += q`. Se guarda con 6 decimales.
  - Salida: se valora a `avg` vigente. `qty_total -= q` y `avg` no cambia.
  - Coste de entrada en recepción: precio de la línea de la orden de compra neto de descuento, convertido a unidad base y a moneda base con el tipo de cambio del documento. **No incluye** impuestos deducibles.
  - Ajuste positivo: al `avg` vigente, o al coste indicado si `qty_total ≤ 0`.
  - Devolución de cliente (F2): entra al coste del movimiento de salida original.
  - Diferencias de precio entre factura de proveedor y recepción: **no** revalorizan en el MVP. Queda registrada como limitación y se revisa con el control de tres vías (F2).
- **Stock = suma de movimientos** (RF-INV-004): `StockLevel` es una caché transaccional. Hay un comando y un endpoint de administración (`GET /inventory/integrity-check`) que comparan los saldos con `SUM(stock_moves)`, y se ejecuta en los tests de flujo y en un job nocturno (F2).
- **Reservas** (RF-VEN-004): al confirmar el pedido se reserva `min(cantidad pendiente, disponible)` por línea en el almacén del pedido. Se permite la reserva parcial y la parte no reservada queda como "pendiente sin stock". Validar el albarán consume la reserva. Anular el pedido la libera. Disponible = `qty_on_hand − qty_reserved`. **Pendiente de recibir** = Σ (cantidad − recibida) de líneas de órdenes de compra confirmadas; se calcula en consulta.
- **Corrección**: un movimiento nunca se edita. Se corrige con un movimiento inverso (`reversed_move_id`).

### 8.4 Ciclo de vida de documentos
- Máquinas de estado explícitas en el servicio (tabla de transiciones). Una transición no válida → `409 INVALID_STATE_TRANSITION`.
- **Pedido de venta**: `draft → confirmed → closed`, y `cancelled` (solo si no hay albaranes validados ni facturas confirmadas). Además, `delivery_status` (`pending|partial|delivered`) e `invoice_status` (`pending|partial|invoiced`) derivados de las cantidades de línea. Se cierra solo cuando está entregado, facturado y todas sus facturas están cobradas (flujo 6.1.8). Los servicios no reservables (líneas `service`) cuentan como entregados.
- **Presupuesto**: `draft → sent → accepted|rejected`, y `cancelled`. El estado `expired` se **calcula** (`sent` y `valid_until < hoy`, en la zona de la empresa), así no hace falta un job. Solo un presupuesto `accepted` se convierte (RF-VEN-003); un caducado se puede reenviar ampliando la validez.
- **Factura de venta**: `draft → confirmed` (inmutable). `payment_status` derivado de `amount_residual` y de los vencimientos: `pending|partial|paid`, y `overdue` si algún vencimiento con fecha < hoy no está cubierto (los cobros se aplican a los vencimientos en orden de fecha). Corrección mediante rectificativa (`credit_note`, importes en positivo con signo semántico, total o parcial, vinculada al original). Una rectificativa confirmada reduce el `amount_residual` del original como si fuera una asignación.
- **Orden de compra**: `draft → confirmed → (received_partial|received) → closed`, y `cancelled`. Cierre manual permitido ("dar por recibida").
- **Albarán y recepción**: `draft → validated`, y `cancelled` (solo en borrador). En el MVP un albarán validado no se anula: se corrige con una devolución (F2) o un ajuste.
- **Factura de proveedor**: `draft → confirmed`, y `cancelled` (en el MVP solo si no tiene pagos; en F2 la anulación genera un asiento de reversión).
- **Aprobaciones** (F2: límite de crédito, órdenes de compra por importe, ajustes): entidad genérica `ApprovalRequest` en core (documento, regla, solicitante, aprobador, estado). En F1, la aprobación de ajustes (RF-INV-007) es simplemente que el permiso `inventory.adjustment.approve` es necesario para confirmar.

### 8.5 Cálculo de importes e impuestos (ADR-012)
- Línea: `importe_bruto_línea = round(cantidad × precio_unitario × (1 − dto%/100), 2*)` (*decimales de la moneda del documento).
- Varios impuestos por línea (p. ej. IVA + recargo de equivalencia, o IVA + retención negativa).
- **Desglose por impuesto a nivel de documento**: se agrupan las líneas por impuesto, se suma la base y `cuota = round(base × tasa/100)`. Es lo habitual en factura y evita las diferencias de céntimos de redondear línea a línea.
- **Precios con impuestos incluidos** (`prices_include_tax = true`): por grupo de combinación de impuestos se suma el bruto con impuestos `G`. Después `base = round(G / (1 + Σtasas/100))` y el resto (`G − base`) se reparte entre los impuestos del grupo proporcionalmente a la tasa, ajustando el último para que cuadre. El total del documento coincide exactamente con la suma de precios introducidos.
- Redondeo `ROUND_HALF_UP`. Hay una función única en `shared/money.py`, cubierta con tests de tabla, y el frontend la replica (solo para la vista previa) en `shared/lib/money.ts`.
- Descuento global de documento: F2 (RF-VEN-013). Se aplicará prorrateado sobre las bases antes de los impuestos.

### 8.6 Eventos de dominio y futura contabilidad (ADR-013)
- Tabla `domain_events` (id, company_id, `event_type`, `aggregate_type`, `aggregate_id`, `occurred_at`, `payload jsonb`, `schema_version`, `accounting_status` `pending|posted|skipped|error`, `processed_at`).
- Eventos que el MVP **debe** emitir, con payload suficiente para generar el asiento sin volver a leer los maestros (importes en moneda del documento **y** en moneda base, desglose por impuesto, tercero, categoría o producto por línea, almacén, fecha):

| Evento | Emisor | Asiento que generará en F2 |
|---|---|---|
| `SalesInvoiceConfirmed` | sales | Cliente (D) / Ventas (H) / IVA repercutido (H) — RF-CON-004 |
| `SalesCreditNoteConfirmed` | sales | Inverso del anterior |
| `SupplierInvoiceConfirmed` | purchasing | Compras o existencias (D) / IVA soportado (D) / Proveedor (H) — RF-CON-005 |
| `SupplierInvoiceCancelled` | purchasing | Reversión |
| `PaymentPosted` / `PaymentCancelled` | treasury | Banco o caja contra cliente o proveedor — RF-CON-006 |
| `StockMoveRecorded` | inventory | Existencias y coste de ventas (configurable) — RF-CON-007 (F3) |
| `InventoryAdjustmentConfirmed` | inventory | Variación de existencias (F3) |

- En F2, el módulo `accounting` se suscribe en proceso: genera el asiento **en la misma transacción** que confirma el documento y marca el evento como `posted`. Para los documentos del MVP habrá un comando de backfill que contabiliza los eventos `pending` desde una fecha de inicio elegida por el usuario, o los marca como `skipped` si la contabilidad empieza con un asiento de apertura.

### 8.7 Jobs y tareas programadas (ADR-015)
- Tabla `jobs` (tipo, payload, estado, intentos, `run_after`, error). Un hilo worker dentro del proceso API la consulta cada pocos segundos con `SKIP LOCKED`. Si el servidor se duerme, los jobs esperan al siguiente arranque.
- Uso: F1, envío de correo de recuperación. F2, informes largos (RNF-REN-003: si un informe estimado supera 10 s se encola y el usuario recibe un aviso y la descarga), importaciones CSV y comprobación de integridad. F3, notificaciones.
- Tareas periódicas: `cron.yml` en GitHub Actions llama a `POST /api/v1/internal/cron/{tarea}` con un secreto (`CRON_SECRET`). En el MVP no hace falta ninguna, porque "caducado" y "vencido" son estados derivados.

### 8.8 PDF (RF-VEN-011)
- WeasyPrint con plantillas Jinja2 por tipo de documento y CSS común (logo, datos de empresa, desglose de impuestos, vencimientos). Se generan **bajo demanda** (`GET .../pdf`) y no se guardan en el MVP. Las facturas confirmadas son inmutables, así que el PDF es reproducible.
- Textos de plantilla desde `locales/` y formatos según la empresa.
- Si en el futuro el PDF de la factura debe ser idéntico aunque cambie la plantilla, se guardará al confirmar (decisión pendiente, poco coste).

---

## 9. Internacionalización y formatos (RNF-I18N)

- Frontend: ningún literal en el JSX (regla ESLint `i18next/no-literal-string` en `src/modules`). Claves por namespace, solo `es` en F1. Los mensajes de error se traducen por `code`.
- Backend: los mensajes de respaldo, los PDF y los correos salen de catálogos en `locales/<lang>/*.json` mediante una función `t()` sencilla.
- Formatos: la empresa define `locale` (p. ej. `es-ES`), `timezone` (p. ej. `Europe/Madrid`), formato de fecha y moneda base. `/auth/me` los devuelve y el frontend formatea con `Intl.NumberFormat`/`Intl.DateTimeFormat` (RNF-I18N-002).
- "Hoy" se calcula siempre en la zona de la empresa, tanto en backend como en frontend, para fechas por defecto, vencidos y caducados.

---

## 10. Navegación y patrones de interacción (para `disenador-ui`)

Menú lateral por módulos, filtrado según permisos:
- **Inicio** (dashboard por rol)
- **Ventas**: Presupuestos · Pedidos · Albaranes · Facturas · Cobros
- **Compras**: Órdenes de compra · Recepciones · Facturas de proveedor · Pagos
- **Inventario**: Stock · Movimientos (kardex) · Ajustes · Almacenes
- **Maestros**: Clientes · Proveedores · Productos · Categorías · Unidades · Impuestos · Monedas y tipos de cambio · Condiciones y métodos de pago
- **Informes**: Ventas (más los de fases posteriores)
- **Configuración**: Empresa · Usuarios · Roles y permisos · Series de numeración · Ejercicios · Auditoría
- Cabecera: selector de empresa (oculto con una sola empresa, F2), usuario (cambiar contraseña, salir).
- Fases posteriores: Contabilidad, Tesorería (ampliada), RRHH, CRM, Proyectos.

Patrones esperados:
1. **Listado → ficha**. Listado con filtros sincronizados en la URL, orden y paginación en servidor, exportación CSV y acceso al detalle con teclado.
2. **Ficha de documento**: cabecera, editor de líneas (`LinesEditor`, navegable con teclado, con alta rápida de producto por código o búsqueda), totales con desglose de impuestos en vivo (vista previa; los oficiales los devuelve el servidor al guardar), **barra de estado** con el estado actual y las acciones permitidas según estado y permisos, y panel **Documentos relacionados**.
3. **Acciones irreversibles** (confirmar factura, validar albarán, confirmar ajuste) con un diálogo que avisa de las consecuencias ("se asignará el número FV-2026-…", "se descontará stock").
4. **Generar documento destino** desde el origen ("Crear albarán" en un pedido) con selección de líneas y cantidades pendientes precargadas.
5. **Conflicto de versión (409)**: diálogo con opción de recargar.
6. **Servidor dormido**: si la primera petición tarda, se muestra `ServerWakeBanner` ("Arrancando el servidor, puede tardar hasta un minuto") y se reintenta `/health` con backoff.
7. **Errores de validación** junto al campo y resumen arriba con enlaces a cada campo.
8. Escritorio y tablet a partir de 1024 px para crear y editar. En móvil, solo consulta y aprobaciones (RNF-ACC-003).

---

## 11. Entornos, despliegue y operación

### 11.1 Entornos
| Entorno | Dónde | BD | Uso |
|---|---|---|---|
| Local | `docker compose up` (postgres, api con recarga, web con Vite, Mailpit) | PostgreSQL en contenedor con volumen | Desarrollo y **uso real a coste cero sin límites** |
| CI | GitHub Actions | Servicio `postgres` del job | Tests y E2E |
| Demo/producción | Vercel + Render + Neon | Neon Free (rama `main`) | Uso desde internet |
| Previews (opcional) | Vercel Preview + rama de Neon | Rama de Neon `preview` | Revisar PRs del frontend |

Instalación local (RNF-DEP-002), objetivo de 5 comandos: `git clone …` → `cp .env.example .env` → `docker compose up -d` → `docker compose exec api make migrate seed` → abrir `http://localhost:5173`.

### 11.2 Plataformas gratuitas propuestas (ADR-017) y sus límites

| Pieza | Plataforma | Límites del plan gratuito (dic. 2026, **verificar al desplegar**) | Mitigación |
|---|---|---|---|
| SPA | Vercel Hobby | Uso no comercial. Proxy a origen externo con espera de hasta 120 s | Proyecto personal. Los 120 s cubren el arranque en frío de Render |
| API | Render Free (Docker) | Se duerme tras 15 min sin tráfico y tarda ~1 min en arrancar. 750 h/mes por workspace. 512 MB de RAM. Disco efímero. Sin *pre-deploy command* | Banner de arranque y reintentos. Nada se guarda en disco (logo en BD; adjuntos en S3 en F2). Migraciones desde GitHub Actions antes del deploy hook |
| BD | Neon Free | 1 GB por proyecto (se bloquean las escrituras al superarlo). 100 CU-h/mes por proyecto. Suspensión tras 5 min (arranque en < 1 s). Historial de restauración de 6 h | Vigilar el tamaño (KPI de administración). Backups propios diarios. Con volumen real, pasar a local u Oracle Cloud Always Free (ver alternativa) |
| Backups y archivo de auditoría | GitHub Actions (cron) + artifacts (decidido, RC-08) | Artifacts: retención configurable y cuota de almacenamiento de la cuenta | `pg_dump -Fc` cifrado con `age`, retención de 14 días (RNF-BCK-001/004) |
| Correo | Brevo (300/día) o Resend (gratis, ~100/día) en producción; Mailpit en local (RC-15) | Cuotas diarias | Solo correo transaccional. Respaldo sin SMTP: el admin genera el enlace de restablecimiento |
| Adjuntos (F2) | Cloudflare R2 (10 GB) o Backblaze B2 | R2 puede pedir método de pago al activarse | Interfaz `StorageBackend` (local o S3) intercambiable |
| Errores | Sentry Developer (gratis) | Cuota mensual de eventos | Opcional |

**Plan B gratuito** (decidido, RC-08: se documenta, no se monta): ejecución local con `docker compose` o una VM de Oracle Cloud Always Free (ARM) con el mismo `docker-compose.yml` y Caddy para HTTPS. Pide tarjeta para verificar y hay riesgo de que reclamen la instancia si está ociosa. 
**Alcance del despliegue gratuito (RC-08)**: Vercel + Render + Neon valen para demo y uso personal. Si el ERP se usa en una empresa real, hay que pasar a Netlify/Cloudflare Pages o a VM propia (Vercel Hobby es solo no comercial); en cualquier caso, sin coste.

**Pegas que hay que aceptar del plan gratuito**: el primer acceso del día tarda hasta un minuto, el límite de 1 GB no aguanta años de volumen S-05 (sí demo y uso ligero), y el RTO de 4 h depende de que haya una persona disponible para restaurar.

### 11.3 Variables de entorno (backend)
`DATABASE_URL` (pooler de Neon, para la app), `DATABASE_URL_DIRECT` (migraciones), `SECRET_KEY`, `ENVIRONMENT` (`local|ci|production`), `ALLOWED_HOSTS`, `TRUSTED_PROXIES`, `CORS_ORIGINS` (solo local), `SESSION_IDLE_MINUTES` (30), `SESSION_ABSOLUTE_HOURS` (12), `LOGIN_MAX_ATTEMPTS` (5), `LOGIN_LOCK_MINUTES` (15), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`, `APP_BASE_URL`, `CRON_SECRET`, `SENTRY_DSN` (opcional), `LOG_LEVEL`, `EXPOSE_OPENAPI`, `MAX_UPLOAD_MB` (10), y en F2 `STORAGE_BACKEND`, `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`.
Frontend (en build): `VITE_SENTRY_DSN` (opcional). La URL de la API es relativa (`/api/v1`), así que no hace falta configurarla.
GitHub Actions secrets: `NEON_DIRECT_URL`, `RENDER_DEPLOY_HOOK`, `BACKUP_AGE_PUBLIC_KEY`, `CRON_SECRET`, `B2_*` (si se usa).

Nota sobre Neon con pooler (PgBouncer en modo transacción): desactivar los *prepared statements* del lado servidor en psycopg (`prepare_threshold=None`) y usar `SET LOCAL` (nunca `SET`) para cualquier variable de sesión.

### 11.4 CI/CD
- `ci.yml` en cada PR: Ruff, mypy, import-linter, pytest con PostgreSQL y cobertura, ESLint, `tsc`, Vitest, build de la web, comprobación de que el cliente Orval está al día con el OpenAPI (se regenera y se compara con `git diff --exit-code`), gitleaks, auditoría de dependencias.
- `e2e.yml`: Playwright sobre `docker compose` en PR a `main` (flujos 6.1 y 6.2; RNF-DEP-007).
- `deploy.yml` en `main`: tests → `alembic upgrade head` contra `DATABASE_URL_DIRECT` → deploy hook de Render. Vercel despliega solo desde Git.
- Las migraciones deben ser **compatibles hacia atrás** con la versión anterior del código durante el despliegue (patrón expand/contract).

### 11.5 Backups y restauración (RNF-BCK)
- `backup.yml` diario a las 03:00 UTC: `pg_dump -Fc` → cifrado `age` → artifact con retención de 14 días (o B2 con regla de ciclo de vida). Avisa por correo de GitHub si falla.
- El historial de 6 h de Neon sirve como red de seguridad adicional, no sustituye las copias.
- `docs/operacion/backup-restauracion.md` (lo escribe `despliegue`): restaurar en una rama nueva de Neon o en local con `pg_restore` y validar con la comprobación de integridad del stock y el recuento por tabla. **Hay que probarlo antes de la primera versión usable** (RNF-BCK-002). Es un criterio de salida del MVP.

### 11.6 Observabilidad
- Logs JSON (`structlog`): `timestamp`, `level`, `request_id`, `user_id`, `company_id`, `method`, `path`, `status`, `duration_ms`. Nunca cuerpos de petición, contraseñas, tokens ni datos personales.
- `GET /api/v1/health` (vivo, sin BD) y `GET /api/v1/health/ready` (comprueba la BD). Render usa `/health`.
- Middleware de tiempos: avisa en el log de las peticiones de más de 2 s (referencia RNF-REN-001).
- Sentry opcional en backend y frontend, con `request_id` correlado.
- KPI técnico en Configuración (admin): tamaño de la BD frente al límite, fecha del último backup correcto (lo informa el workflow mediante el endpoint cron) y resultado de la comprobación de integridad del stock.

---

## 12. Fases posteriores: entidades previstas (para no bloquear el diseño actual)

- **accounting (F2)**: `Account` (árbol, tipo), `AccountTemplate` (plantillas PGC PYMES y genérica; se cargan desde CSV), `FiscalPeriod` (mensual, abierto/cerrado), `Journal`, `JournalEntry` + `JournalEntryLine` (inmutable una vez confirmado, `source_type/id`, `reversal_of_id`), `AccountMapping` (cuentas por defecto por empresa, categoría o producto, RF-CON-008). Los informes (diario, mayor, sumas y saldos, balance, PyG, liquidación de impuestos) se resuelven con consultas SQL de lectura, sin tablas de saldos en un principio. Se valorará materializar saldos por periodo si fallan los tiempos.
- **treasury (F2)**: `BankAccount`, `BankStatement`/`Line` (importación CSV con mapeo de columnas guardado), `Reconciliation`, anticipos (`Payment` sin asignación completa, marcado como anticipo).
- **hr (F3)**: `Employee` (con datos sensibles en columnas aparte o tabla `EmployeeSensitive` con permiso propio), `Department` (árbol), `AbsenceType`, `AbsenceAllocation`, `AbsenceRequest`, `PayrollConcept`, `Payslip` + líneas.
- **crm (F3)**: `Lead`, `Opportunity`, `PipelineStage`, `Activity` (polimórfica sobre lead, oportunidad o cliente).
- **projects (F4)**: `Project`, `Task`, `Timesheet`.

---

## 13. Riesgos y decisiones pendientes

| # | Riesgo / pendiente | Impacto | Mitigación / quién decide |
|---|---|---|---|
| RK-01 | 1 GB de Neon Free insuficiente para el volumen S-05 a medio plazo (documentos + auditoría) | Escrituras bloqueadas | Auditoría limitada a 12 meses en BD (ADR-026). Vigilar tamaño. Plan B gratuito: local u Oracle Always Free |
| RK-02 | Arranque en frío de Render (~1 min) | Mala primera impresión | Banner y reintentos. Opcional: monitor de disponibilidad en horario laboral (consume horas). **Usuario** |
| RK-03 | Vercel Hobby es solo para uso no comercial | Si el ERP se usa en una empresa real, incumple las condiciones | Decidido (RC-08): Vercel solo para demo/uso personal; para uso empresarial, Netlify o Cloudflare Pages (este último necesitaría una Function como proxy) o VM propia |
| RK-04 | Que no se aplique el filtro por empresa en SQL crudo de informes | Fuga de datos entre empresas | Helper `tenant_sql()`, tests de aislamiento y RLS en F2 (ADR-007). **Arquitecto/seguridad** |
| RK-05 | Coste medio sin revalorizar por diferencias de factura de proveedor | Valoración aproximada | Aceptado en MVP. Revisar en F2 junto con tres vías |
| RK-06 | Exactitud del cálculo de impuestos con precios con IVA incluido | Descuadres de céntimos | Algoritmo único (§8.5) con tests de tabla compartidos entre back y front |
| RK-07 | Cambios en las condiciones de los planes gratuitos | Hay que migrar | Todo en Docker y Postgres estándar, sin dependencias propietarias |
| RK-08 | WeasyPrint con 512 MB de RAM y documentos de muchas líneas | Errores por falta de memoria | Probar con 100 líneas en el sprint de PDF. Generar de uno en uno |
| PD-01 | ¿RLS de PostgreSQL desde F2? | Seguridad frente a complejidad | ADR-007 |
| PD-02 | ¿Guardar el PDF de la factura al confirmarla? | Fidelidad legal | §8.8 |
| PD-03 | ¿Separar series por tipo de rectificativa? | Requisito fiscal según país | ADR-018 |
| PD-04 | Proveedor de backups | Resuelto (RC-08): artifacts de GitHub Actions | ADR-017 |
