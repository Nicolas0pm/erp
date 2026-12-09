> Estado: BORRADOR — pendiente de revisión del usuario

# ERP para PyME — Registro de decisiones (ADR)

Versión 0.1 · 2026-12-08

Formato: contexto, decisión, alternativas consideradas y consecuencias. Estados posibles: **Propuesta** (pendiente de revisión), **Aceptada**, **Sustituida por ADR-NNN**. Todas están en *Propuesta* hasta que el usuario las revise, salvo las que llevan una línea **Estado** (aceptadas el 2026-12-08, grupo A de `08-revision-coherencia.md` §5bis).

Las decisiones **difíciles de revertir** llevan la marca ⚠ (base de datos, lenguaje del backend, modelo de autenticación, modelo multiempresa, modelo de stock y numeración).

| ADR | Título | Revertir |
|---|---|---|
| 001 | Monolito modular | Medio |
| 002 | Backend en Python + FastAPI + SQLAlchemy | ⚠ Difícil |
| 003 | PostgreSQL y convenciones de datos | ⚠ Difícil |
| 004 | Stack de frontend | Medio |
| 005 | Cliente API generado desde OpenAPI (Orval) | Fácil |
| 006 | Sesiones en servidor con cookie y mismo origen | ⚠ Difícil |
| 007 | Multiempresa con `company_id` desde el inicio | ⚠ Difícil |
| 008 | RBAC con permisos `módulo.recurso.acción` por empresa | Medio |
| 009 | Auditoría en la aplicación, append-only | Medio |
| 010 | Numeración sin saltos por serie y ejercicio | ⚠ Difícil |
| 011 | Movimientos de stock inmutables y coste medio por empresa | ⚠ Difícil |
| 012 | Dinero, redondeo e impuestos (con y sin impuestos incluidos) | ⚠ Difícil |
| 013 | Eventos de dominio persistidos para la futura contabilidad | Medio |
| 014 | Concurrencia optimista con `version` | Fácil |
| 015 | Jobs sin broker (PostgreSQL + worker en proceso) | Fácil |
| 016 | PDF con WeasyPrint | Fácil |
| 017 | Despliegue gratuito: Vercel + Render + Neon + backups en GitHub Actions | Fácil |
| 018 | Fiscalidad genérica y plan de cuentas cargable (plantilla PGC) | Medio |
| 019 | Tesorería mínima en el MVP | Medio |
| 020 | Terceros unificados (cliente/proveedor) | ⚠ Difícil |
| 021 | Interpretaciones de requisitos del MVP | Fácil |
| 022 | i18n, fechas y zona horaria | Medio |
| 023 | RGPD básico | Fácil |
| 024 | Estrategia de pruebas | Fácil |
| 025 | Restricción general: todo debe ser gratuito | Fácil |
| 026 | Retención de auditoría: 12 meses en BD y exportación | Medio |

---

## ADR-001 — Monolito modular

- **Contexto**: hay 11 módulos con mucha interacción transaccional (un albarán mueve stock; una factura actualiza pedidos y, en el futuro, la contabilidad). Lo desarrolla una sola persona con agentes, en planes gratuitos con una única instancia.
- **Decisión**: un solo backend desplegable con módulos internos (`core`, `masterdata`, `inventory`, `sales`, `purchasing`, `treasury`, `reporting` y después `accounting`, `hr`, `crm`, `projects`). Cada módulo es dueño de sus tablas y expone `public.py`. Los límites y la ausencia de ciclos se comprueban con `import-linter` en CI. Las operaciones que cruzan módulos se hacen con llamadas síncronas dentro de la misma transacción.
- **Alternativas**: microservicios (transacciones distribuidas y sagas sin ninguna necesidad; imposible en planes gratuitos); monolito sin módulos (más rápido al principio, pero un ERP acaba siendo inmantenible).
- **Consecuencias**: atomicidad sencilla (RNF-AUD-002) y un solo despliegue. Hay que mantener la disciplina de límites. Si algún día hiciera falta extraer un módulo, `public.py` y los eventos son el punto de corte.

## ADR-002 ⚠ — Backend en Python 3.13 + FastAPI + SQLAlchemy 2 + Alembic

- **Estado**: Aceptado — 2026-12-08 (usuario; ver `08-revision-coherencia.md` §5bis).

- **Contexto**: el usuario deja libre la elección del backend. Los requisitos críticos son exactitud decimal, transacciones con bloqueos, un modelo relacional rico, generación de PDF, poca memoria y un contrato de API tipado para React.
- **Decisión**: Python 3.13, FastAPI con endpoints síncronos, Pydantic v2, SQLAlchemy 2 (síncrono, psycopg 3), Alembic, WeasyPrint, `uv`, Ruff y mypy.
- **Alternativas**:
  - NestJS/Fastify + Prisma o Drizzle (TypeScript). Ventaja: un solo lenguaje. Inconvenientes: decimales con librería externa y más propenso a errores; Prisma limita los bloqueos y el SQL avanzado.
  - Django + DRF. Ventaja: ORM, migraciones y admin integrados. Inconvenientes: OpenAPI menos fiel, serializadores verbosos y un admin que no se usaría.
  - FastAPI asíncrono: no aporta nada con 20 usuarios y complica SQLAlchemy (lazy loading).
- **Consecuencias**: `Decimal` nativo; el OpenAPI generado alimenta el cliente TS (ADR-005). Es difícil cambiar de lenguaje más adelante. Los agentes `backend-dev` y `base-datos` trabajan en Python y SQL.

## ADR-003 ⚠ — PostgreSQL y convenciones de datos

- **Contexto**: hace falta una BD relacional real y persistente (RNF-DEP-003), integridad referencial y decimales exactos (RNF-AUD-003), y bloqueos de fila para la numeración y el stock.
- **Decisión**: PostgreSQL 17+ (la misma versión en local y en producción). IDs UUIDv7 generados en el backend. `NUMERIC` con escalas fijas (importes 19,4; precios, costes y tipos 19,6; cantidades 18,6). `DATE` para fechas de negocio y `timestamptz` para instantes. Estados como `TEXT + CHECK`. Triggers de inmutabilidad. El rol de la aplicación no es propietario de las tablas. Extensión `pg_trgm` para búsquedas.
- **Alternativas**: SQLite (sin concurrencia real ni `FOR UPDATE`, y no es lo que pide el usuario); MySQL (sin ventaja; peor soporte de `jsonb` y de restricciones); IDs `bigint` (más compactos, pero exponen el volumen y facilitan la enumeración de recursos; aceptable, pero se descarta).
- **Consecuencias**: no se usa nada exclusivo de un proveedor (Neon, Supabase o local son intercambiables). UUIDv7 ocupa 16 bytes por clave, impacto menor con este volumen.

## ADR-004 — Stack de frontend

- **Contexto**: React es obligatorio. Es una aplicación de gestión con muchos formularios, rejillas de líneas, listados filtrables, accesibilidad AA y uso con teclado.
- **Decisión**: React 19 + TypeScript strict + Vite. React Router v7 (SPA). Mantine (UI, fechas, notificaciones, modales, gráficos). TanStack Query (estado de servidor). React Hook Form + Zod (formularios). TanStack Table (listados y editor de líneas propios). i18next. `big.js` para importes. dayjs con zona horaria. Vitest, Testing Library, MSW y Playwright.
- **Alternativas**: MUI (DataGrid avanzado de pago, pesado); Ant Design (pesado, estilo propio); shadcn/ui + Tailwind (más trabajo de montaje); Redux o Zustand (innecesarios con TanStack Query); Next.js (no hace falta SSR y complica el despliegue); AG Grid (pesado y con licencia en funciones avanzadas).
- **Consecuencias**: un único sistema de diseño y componentes accesibles de partida. `DataTable` y `LinesEditor` son piezas propias críticas y se construyen pronto (sprint 1-2).

## ADR-005 — Cliente API generado desde OpenAPI (Orval)

- **Contexto**: el contrato tiene que estar sincronizado entre el backend Python y el frontend TS.
- **Decisión**: Orval genera tipos, hooks de TanStack Query y esquemas Zod desde `openapi.json`. El código generado se versiona en `apps/web/src/api/generated/` y en CI se regenera y se compara (`git diff --exit-code`).
- **Alternativas**: tipos escritos a mano (se desincronizan); `openapi-typescript` + `openapi-fetch` (más ligero, pero sin hooks ni Zod); tRPC (exige TS en el backend).
- **Consecuencias**: un cambio en el backend obliga a regenerar el cliente. Los esquemas Pydantic tienen que estar bien anotados (`Decimal` como string con `pattern`).

## ADR-006 ⚠ — Sesiones en servidor con cookie HttpOnly y mismo origen

- **Estado**: Aceptado — 2026-12-08 (usuario; ver `08-revision-coherencia.md` §5bis).

- **Contexto**: se necesitan caducidad por inactividad (30 min), bloqueo, revocación inmediata al desactivar un usuario y protección XSS/CSRF. El frontend y el backend están en plataformas distintas, y Safari bloquea las cookies de terceros.
- **Decisión**: token opaco en la cookie `erp_session` (HttpOnly, Secure, SameSite=Lax) con el hash guardado en la tabla `sessions`. CSRF por doble envío (`erp_csrf` + `X-CSRF-Token`). **Vercel reescribe `/api/*` hacia Render**, de modo que el navegador solo ve un origen. La empresa activa se guarda en la sesión.
- **Alternativas**: JWT en `localStorage` (vulnerable a XSS, sin revocación ni inactividad real); JWT en cookie más refresh token (más piezas, misma necesidad de estado para revocar); cookies `SameSite=None` entre dominios (bloqueadas en Safari); empresa activa en cabecera `X-Company-Id` (permite una empresa distinta por pestaña, pero rompe los enlaces directos a PDF y CSV).
- **Consecuencias**: una consulta de sesión por petición (indexada; coste despreciable). Dependemos de que la plataforma del frontend haga de proxy (Vercel o Netlify; Cloudflare Pages necesitaría una Function). Todas las pestañas comparten la empresa activa. **Para revisar**: si quieres trabajar con varias empresas a la vez en pestañas distintas, hay que cambiar a cabecera y generar URLs firmadas para las descargas.

## ADR-007 ⚠ — Multiempresa con `company_id` desde el inicio (supuesto SA-01)

- **Estado**: Aceptado — 2026-12-08 (usuario; ver `08-revision-coherencia.md` §5bis).

- **Contexto**: RF-NUC-005 (multiempresa) llega en F2, pero añadir `company_id` más tarde obligaría a migrar todas las tablas. RNF-SEG-006 exige aislamiento comprobado con tests.
- **Decisión**: `company_id NOT NULL` en todas las tablas de negocio desde la primera migración. FKs compuestas `(company_id, id)`. Filtro automático en el ORM (`with_loader_criteria`) a partir del contexto de sesión. Helper obligatorio para SQL crudo. Suite de tests de aislamiento con dos empresas. Los roles son por empresa.
- **Alternativas**: un esquema PostgreSQL por empresa (aislamiento fuerte, pero migraciones N veces y más difícil en Neon); una base de datos por empresa (no cabe en planes gratuitos); RLS desde el MVP (defensa muy sólida, pero complica las migraciones, el pooler y los tests cuando todavía solo hay una empresa).
- **Consecuencias**: un coste pequeño en cada tabla e índice, y la multiempresa de F2 se reduce casi a interfaz. **Decisión pendiente (PD-01)**: activar Row-Level Security en F2 como cuarta capa. Recomendación del arquitecto: sí, cuando se habilite la creación de una segunda empresa.

## ADR-008 — RBAC con permisos `módulo.recurso.acción`, roles por empresa

- **Contexto**: hay 8 roles predefinidos, roles personalizados y acciones ver/crear/editar/aprobar/anular/exportar (RF-NUC-003). La matriz de requisitos es de alto nivel.
- **Decisión**: catálogo de permisos definido en el código (`permissions.py`) y sembrado en BD. Roles por empresa que agrupan permisos. Un usuario puede tener varios roles por empresa (unión de permisos). Comprobación en cada endpoint con `require()` y un test que falla si una ruta no declara permiso. Las reglas de "solo lo propio" se escriben como políticas en el servicio. Permiso adicional `masterdata.product.view_cost` para ocultar costes.
- **Concreción de la matriz** (para revisar): Almacén recibe `purchasing.receipt.*` y `sales.delivery.*` (los flujos 6.1.4 y 6.2.4 le asignan albaranes y recepciones, aunque la matriz diga "Ventas/Compras: L").
- **Alternativas**: roles fijos sin permisos finos (no cumple RF-NUC-003); ABAC o motores de políticas como Casbin u OPA (sobredimensionado).
- **Consecuencias**: hay que mantener la siembra de permisos al añadir endpoints. El frontend recibe la lista efectiva en `/auth/me`.

## ADR-009 — Auditoría en la aplicación, append-only

- **Contexto**: RF-NUC-008/009 y RNF-AUD-001 piden quién, cuándo, qué y valores anterior/nuevo, sin edición posible, durante 5 años (sustituido por ADR-026: 12 meses en BD y exportación).
- **Decisión**: captura automática en `before_flush` de SQLAlchemy (modelos con `AuditMixin`) más entradas explícitas para las acciones de negocio, escritas **en la misma transacción**, en la tabla `audit_log` con `jsonb` de cambios. Trigger que bloquea UPDATE/DELETE y privilegios de solo INSERT/SELECT. Se excluyen los secretos y se enmascaran los datos sensibles.
- **Alternativas**: triggers de BD genéricos (no conocen al usuario de la aplicación salvo con `SET LOCAL`, el diff semántico es peor y es más difícil de probar); CDC con Debezium (infraestructura extra); tablas de historial por entidad (duplican el esquema).
- **Consecuencias**: cualquier escritura que no pase por el ORM (SQL masivo) tiene que auditarse a mano; esto se revisa en el código. Crecimiento de la tabla: particionada por mes y con retención de 12 meses en BD, ver ADR-026.

## ADR-010 ⚠ — Numeración sin saltos por serie y ejercicio (supuesto SA-03)

- **Estado**: Aceptado — 2026-12-08 (usuario; ver `08-revision-coherencia.md` §5bis).

- **Contexto**: RF-NUC-006 y el supuesto del usuario exigen facturas sin saltos ni duplicados, con formato `FV-2026-0001`.
- **Decisión**: tablas `document_series` y `document_sequences(series, fiscal_year, next_number)`. El número se asigna con `SELECT … FOR UPDATE` en la transacción de confirmación. Las facturas se numeran **solo al confirmar**; los borradores no tienen número y se pueden borrar. El resto de documentos se numera al crearlos y nunca se borra (solo se anula). La fecha de una factura no puede ser anterior a la de la última confirmada de su serie.
- **Alternativas**: `SEQUENCE` de PostgreSQL (no es transaccional, deja saltos); numerar al crear el borrador (deja saltos al borrar); `MAX(number)+1` (condiciones de carrera).
- **Consecuencias**: las confirmaciones de una misma serie se serializan (aceptable con este volumen). Las rectificativas tienen su propia serie (`sales_credit_note`) por defecto. **Pendiente (PD-03)**: si una normativa concreta exige series específicas por tipo de rectificación; si no, no se separan más series.

## ADR-011 ⚠ — Movimientos de stock inmutables, saldos materializados y coste medio por empresa

- **Estado**: Aceptado — 2026-12-08 (usuario; ver `08-revision-coherencia.md` §5bis).

- **Contexto**: RF-INV-003/004/009/012 piden movimientos inmutables, stock igual a la suma de movimientos, coste medio ponderado y bloqueo del stock negativo.
- **Decisión**: `stock_moves` append-only (trigger). Saldos en `stock_levels` (producto × almacén) y coste en `product_costs` (producto × empresa), actualizados en la misma transacción con bloqueo de fila ordenado. Cada salida guarda el coste usado. Las correcciones son movimientos inversos. Hay una comprobación de integridad que compara saldos con la suma de movimientos. **Coste medio por empresa** (no por almacén), y las transferencias no lo alteran. Las reservas se guardan en una tabla y se reflejan en `qty_reserved`.
- **Alternativas**: calcular el stock siempre con `SUM()` (correcto pero lento con 50.000 productos y años de movimientos; RNF-REN-001); coste por almacén (más exacto en algunos negocios, pero complica las transferencias, que tendrían que llevar coste); FIFO (Won't).
- **Consecuencias**: la caché siempre es coherente si toda escritura pasa por `inventory.public`. Las diferencias de precio en facturas de proveedor no revalorizan en el MVP (riesgo RK-05). Decidido: por empresa.

## ADR-012 ⚠ — Dinero, redondeo e impuestos, con y sin impuestos incluidos (supuesto SA-04)

- **Estado**: Aceptado — 2026-12-08 (usuario; ver `08-revision-coherencia.md` §5bis).

- **Contexto**: hay que evitar errores de coma flotante (RNF-AUD-003), dar soporte a precios con y sin impuestos y a varios impuestos por línea (IVA, recargo, retención).
- **Decisión**: `Decimal` en el backend y strings en JSON. Redondeo `ROUND_HALF_UP` a los decimales de la moneda. Desglose de impuestos **por documento agrupando por impuesto** (base sumada × tasa, redondeada una vez). Indicador `prices_include_tax` por documento (el valor por defecto lo da la empresa) con el algoritmo de §8.5 de arquitectura, que hace que el total coincida exactamente con lo introducido. Una única implementación en `shared/money.py` con tests de tabla. El frontend replica el cálculo solo para la vista previa.
- **Alternativas**: impuesto redondeado por línea (descuadres frente al desglose de la factura); enteros en céntimos (incómodo con precios unitarios de más decimales); `float` (descartado).
- **Consecuencias**: el algoritmo hay que validarlo con casos reales antes del sprint de ventas. Si un país exige el redondeo por línea, se añade un ajuste de empresa `tax_rounding = document|line`.

## ADR-013 — Eventos de dominio persistidos para la futura contabilidad (supuesto SA-05)

- **Contexto**: la contabilidad llega en F2, pero las facturas, los cobros y los movimientos del MVP tienen que poder contabilizarse después. Además, Ventas y Compras no deben depender de Contabilidad.
- **Decisión**: bus de eventos en proceso y tabla `domain_events` escrita en la misma transacción. El payload es autosuficiente (importes en moneda del documento y en moneda base, desglose de impuestos, tercero, categoría o producto). Eventos mínimos: `SalesInvoiceConfirmed`, `SalesCreditNoteConfirmed`, `SupplierInvoiceConfirmed`, `SupplierInvoiceCancelled`, `PaymentPosted`, `PaymentCancelled`, `StockMoveRecorded`, `InventoryAdjustmentConfirmed`. En F2, `accounting` se suscribe y genera el asiento en la misma transacción, y un comando de backfill contabiliza los eventos pendientes desde una fecha elegida.
- **Alternativas**: generar asientos leyendo los documentos en F2 (posible, pero acopla Contabilidad a las tablas de los demás); un broker externo como Redis o RabbitMQ (infraestructura innecesaria).
- **Consecuencias**: el esquema del payload se versiona (`schema_version`). Hay que probar que cada evento contiene lo necesario para construir su asiento (tests de contrato en F1 con un asiento "simulado").

## ADR-014 — Concurrencia optimista con `version`

- **Contexto**: RNF-AUD-004 pide que si dos usuarios editan a la vez, el segundo guardado se rechace.
- **Decisión**: columna `version` (`version_id_col` de SQLAlchemy). Los PATCH y las acciones envían `version`, y si no coincide se devuelve `409 VERSION_CONFLICT`. Las operaciones que tocan stock o numeración usan además bloqueos pesimistas de fila.
- **Alternativas**: bloqueo pesimista de edición ("documento abierto por X"; los bloqueos se quedan colgados); last-write-wins (incumple el requisito); ETag/If-Match (equivalente, pero menos cómodo en formularios).
- **Consecuencias**: el frontend tiene que guardar y enviar `version` y gestionar el 409.

## ADR-015 — Jobs sin broker (tabla PostgreSQL + worker en proceso)

- **Contexto**: hay tareas en segundo plano (correo, informes largos de RNF-REN-003, importaciones CSV en F2) y no hay Redis gratuito fiable ni workers separados en el plan gratuito.
- **Decisión**: tabla `jobs` y un hilo worker en el proceso de la API (`FOR UPDATE SKIP LOCKED`). Las tareas periódicas las lanza un cron de GitHub Actions contra `/internal/cron/*` con secreto. Los estados "caducado" y "vencido" se calculan al consultar, sin jobs.
- **Alternativas**: Celery o RQ con Redis (servicios extra, y Upstash gratuito tiene límites de peticiones); APScheduler en proceso (no se ejecuta mientras Render duerme); `BackgroundTasks` de FastAPI sola (se pierden las tareas si el proceso se reinicia).
- **Consecuencias**: los jobs esperan a que el servidor despierte. Si el volumen crece, se puede separar el worker en otro proceso sin cambiar la interfaz.

## ADR-016 — PDF con WeasyPrint + Jinja2

- **Contexto**: RF-VEN-011 pide PDF de presupuesto, pedido, albarán y factura con logo, y el servidor tiene 512 MB.
- **Decisión**: plantillas HTML/CSS (Jinja2 con autoescape) renderizadas con WeasyPrint en el backend, bajo demanda.
- **Alternativas**: Chromium headless o Playwright (más de 300 MB de RAM, no cabe); ReportLab (ligero, pero las plantillas son código y cuesta mantenerlas); generación en el cliente con `@react-pdf/renderer` (duplica la lógica y los datos de empresa; peor para enviar PDF por correo en F3).
- **Consecuencias**: la imagen Docker necesita Pango y fuentes. Hay que probar el consumo de memoria con documentos de 100 líneas (riesgo RK-08). **Pendiente (PD-02)**: guardar el PDF de la factura al confirmarla.

## ADR-017 — Despliegue gratuito: Vercel + Render + Neon + backups en GitHub Actions

- **Estado**: Aceptado — 2026-12-08 (usuario; ver `08-revision-coherencia.md` §5bis).

- **Contexto**: RNF-DEP-001 exige coste 0. Además: BD persistente, HTTPS, backups diarios fuera del servidor con retención de 14 días.
- **Decisión**: SPA en Vercel Hobby con rewrite `/api/*` → Render (espera de hasta 120 s, suficiente para el arranque en frío). API en Render Free (Docker). PostgreSQL en Neon Free (1 GB por proyecto, sin caducidad). Migraciones y deploy desde GitHub Actions. Backup nocturno `pg_dump` cifrado con `age` como artifact de 14 días (o Backblaze B2). Correo con Brevo o Resend gratis. Docker Compose para uso local sin límites.
- **Alternativas**: Render Postgres Free (caduca a los 30 días y no tiene backups: descartado); Supabase Free (500 MB y se pausa tras una semana sin actividad); Fly.io y Railway (ya no tienen plan gratuito permanente); Koyeb Free (alternativa válida a Render para la API); Netlify (alternativa a Vercel); Oracle Cloud Always Free VM (sin límites prácticos de volumen, pero pide tarjeta, hay que administrarla y pueden reclamar la instancia si está ociosa: queda como plan B).
- **Consecuencias**: el primer acceso tras 15 min de inactividad tarda unos 60 s. El límite de 1 GB no sirve para el volumen S-05 completo durante años. Vercel Hobby es solo para uso no comercial (RK-03). Los límites se verificarán al desplegar (pueden cambiar). **Decidido (RC-08)**: solo para demo y uso personal; backups como artifacts de GitHub Actions (sin B2); plan B gratuito (Oracle Cloud Always Free o local) documentado sin montar; si se usa en una empresa real, migrar a Netlify/Cloudflare Pages o a VM propia.

## ADR-018 — Fiscalidad genérica y plan de cuentas cargable (supuesto SA-02)

- **Contexto**: no hay país fijado (pregunta abierta 1). Por S-01 y S-06 no se hace localización oficial.
- **Decisión**: impuestos como porcentajes configurables (los negativos sirven para retenciones), varios por línea, con vigencia y cuenta contable asociada. Por defecto se siembran IVA 21/10/4/0 % y recargo de equivalencia como **datos de ejemplo** editables. En F2, plan de cuentas cargable desde plantillas CSV: "PGC PYMES (España)" por defecto y "Genérico". Cada empresa elige plantilla al activar la contabilidad.
- **Alternativas**: localización española completa (SII, VeriFactu, TicketBAI: fuera de alcance); motor de impuestos con reglas por tipo de tercero o región (sobredimensionado; se añadirían posiciones fiscales si hiciera falta).
- **Consecuencias**: sirve para cualquier país de forma básica, pero no garantiza el cumplimiento legal de las facturas en ningún país concreto. **Para revisar**: si el objetivo es España, valorar en el futuro el cumplimiento de VeriFactu (fuera de alcance según los requisitos).

## ADR-019 — Tesorería mínima en el MVP

- **Estado**: Aceptado — 2026-12-08 (usuario; ver `08-revision-coherencia.md` §5bis).

- **Contexto**: RF-VEN-015 y RF-COM-011 (estado de cobro y pago) son M en F1, pero Tesorería está en F2.
- **Decisión**: en F1 se incluyen `Payment` y `PaymentAllocation` (cobros y pagos asignados a facturas, sin anticipos, sin cuentas bancarias y sin asientos). F2 añade cuentas bancarias, conciliación, anticipos y asientos sobre las mismas tablas.
- **Alternativas**: marcar a mano la factura como "cobrada" (habría que migrar después y no da trazabilidad); adelantar toda Tesorería al MVP (amplía el alcance).
- **Consecuencias**: el MVP permite "registrar cobro". Decidido (RC-14): Ventas registra cobros y Compras registra pagos (Contabilidad y Admin también), mediante los permisos `treasury.payment.create_inbound/outbound`.

## ADR-020 ⚠ — Terceros unificados (cliente/proveedor)

- **Estado**: Aceptado — 2026-12-08 (usuario; ver `08-revision-coherencia.md` §5bis).

- **Contexto**: un mismo tercero puede ser cliente y proveedor. RF-MAE-003 pide NIF único por empresa. Clientes y proveedores comparten direcciones y contactos.
- **Decisión**: una entidad `Partner` con `is_customer`/`is_supplier` y los campos de cada perfil. La API expone `/customers` y `/suppliers` con permisos separados.
- **Alternativas**: tablas separadas (duplican datos y el NIF de un mismo tercero; complican RF-MAE-003); modelo "party" con roles en tabla aparte (más flexible para empleados o leads, pero más complejo; los leads y empleados son entidades propias en F3).
- **Consecuencias**: hay que filtrar siempre por rol en los listados. Para los clientes en Contabilidad, F2 usará cuentas por defecto por tercero (430/400) sin duplicar el tercero.

## ADR-021 — Interpretaciones de requisitos del MVP (para revisar)

- **Contexto**: hay huecos entre fases y en la matriz de permisos.
- **Decisión**:
  1. KPI "productos bajo mínimo" (RF-INF-001, F1): como el stock mínimo es F2, en F1 muestra "productos sin stock disponible".
  2. Almacén puede crear y validar albaranes y recepciones (ver ADR-008).
  3. En el MVP, un albarán o recepción validado no se anula: se corrige con un ajuste. Las devoluciones son F2.
  4. Una factura de proveedor confirmada se puede anular en F1 si no tiene pagos (no es un documento fiscal emitido por la empresa).
  5. Solo moneda base en documentos de F1 (la multimoneda es F2), aunque el esquema ya guarda moneda y tipo de cambio.
  6. El estado `expired` del presupuesto y `overdue` de la factura se calculan, no se guardan.
- **Alternativas**: adelantar RF-INV-011 al MVP.
- **Consecuencias**: el alcance del MVP queda acotado. Cada punto se puede cambiar sin afectar a la arquitectura.

## ADR-022 — i18n, fechas y zona horaria

- **Contexto**: RNF-I18N-001..004.
- **Decisión**: i18next en el frontend, sin literales (regla de lint) y con traducción de errores por `code`. Catálogos JSON en el backend para PDF y correos. Formatos con `Intl` según el `locale` de la empresa. `timestamptz` en UTC; fechas de negocio como `DATE` local; "hoy" se calcula en la zona de la empresa.
- **Alternativas**: traducir en el backend y enviar textos (acopla la API al idioma); guardar todo como timestamp (las fechas de factura cambiarían de día según la zona).
- **Consecuencias**: un poco más de disciplina al escribir la interfaz. Añadir un idioma es añadir catálogos.

## ADR-023 — RGPD básico (supuesto SA-06)

- **Contexto**: pregunta abierta 10. Hay datos personales de contactos, usuarios y, en F3, empleados.
- **Decisión**: F1: minimización; nada personal en logs (solo IDs); acceso por permisos; contraseñas con Argon2id; HTTPS; backups cifrados; un texto de privacidad configurable en el login. F2: exportación de los datos de un tercero (JSON/CSV). F3: anonimización de terceros y empleados sin documentos que obliguen a conservarlos, y datos sensibles de empleados con permiso propio, enmascarados en auditoría.
- **Alternativas**: un módulo completo de RGPD (registro de actividades, consentimientos): fuera de alcance.
- **Consecuencias**: la auditoría conserva valores históricos. La anonimización tendrá que tratar también las entradas de auditoría del tercero (decisión a detallar en F3).

## ADR-024 — Estrategia de pruebas

- **Contexto**: RNF-DEP-007 (flujos críticos en CI), RNF-SEG-006 (aislamiento), exactitud de stock e impuestos.
- **Decisión**:
  - Backend: tests unitarios de `money`, numeración y coste medio (tablas de casos). Tests de integración por endpoint contra PostgreSQL real con transacción revertida por test. Suite de aislamiento multiempresa. Test de "toda ruta declara permiso". Tests de flujo 6.1 y 6.2 a nivel API con comprobación de integridad del stock.
  - Frontend: Vitest y Testing Library en `DataTable`, `LinesEditor` y formularios. Playwright E2E de los flujos 6.1 (pasos 1-5) y 6.2 (pasos 1-5).
  - Cobertura orientativa: ≥ 80 % en `shared/` y servicios de dominio.
  - Prueba de carga ligera con datos sintéticos S-05 (Locust o k6 en local) antes de cerrar el MVP.
- **Alternativas**: SQLite en tests (comportamiento distinto en bloqueos y restricciones: descartado).
- **Consecuencias**: la CI necesita un servicio PostgreSQL (gratis en GitHub Actions). Los E2E se ejecutan en los PR a `main` para ahorrar minutos.

## ADR-025 — Restricción general: todo debe ser gratuito

- **Estado**: Aceptado — 2026-12-08 (usuario).
- **Contexto**: proyecto personal sin presupuesto (RNF-DEP-001, S-10).
- **Decisión**: toda herramienta, servicio o librería tiene coste cero (código abierto o plan gratuito). Se incluyen el stack, la CI, el alojamiento, el correo, los backups y el almacenamiento de archivado. Una propuesta que implique pago se descarta o se anota como plan B opcional. Antes de adoptar un servicio se verifican los límites vigentes de su plan gratuito.
- **Alternativas**: planes de pago para uso empresarial real (fuera de alcance).
- **Consecuencias**: límites de los planes (1 GB de BD, arranque en frío, uso no comercial en Vercel Hobby) condicionan el diseño; ver ADR-017 y ADR-026.

## ADR-026 — Retención de auditoría: 12 meses en BD y exportación

- **Estado**: Aceptado — 2026-12-08 (usuario; RC-11).
- **Contexto**: 5 años de auditoría con el volumen S-05 no caben en 1 GB de Neon Free (RK-01).
- **Decisión**: `audit_log` particionada por mes (una partición anual no permite mantener exactamente 12 meses; ver `06` §10.1). La BD conserva 12 meses; lo anterior se exporta comprimido (y cifrado) a almacenamiento gratuito (artifacts de GitHub u otro) y se retira de la BD. El borrado respeta el carácter append-only: se hace por partición, con un procedimiento de mantenimiento, no desde la aplicación.
- **Alternativas**: retención de 5 años en BD (no cabe); bajar el volumen objetivo.
- **Consecuencias**: la consulta de auditoría en la aplicación solo cubre 12 meses; el resto requiere recuperar el archivo exportado. Los artifacts de GitHub caducan, así que hay que fijar dónde se guarda el archivo a largo plazo (pregunta abierta, ver 05 §6).
