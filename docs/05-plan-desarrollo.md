> Estado: BORRADOR — pendiente de revisión del usuario

# ERP para PyME — Plan de desarrollo

Versión 0.1 · 2026-12-08 · Basado en `01-requisitos.md`, `02-arquitectura.md`, `03-api.md` y `04-decisiones.md`.

## 0. Cómo leer este plan

- **Sprints** de duración orientativa (unas 2 semanas de trabajo efectivo). No hay fecha comprometida (proyecto personal). El orden importa más que la duración.
- **Agentes**: `disenador-ui`, `base-datos`, `backend-dev`, `frontend-dev`, `despliegue`, `revisor-codigo`, `seguridad-pentest`.
- **ID de tarea** `S<sprint>.<n>`. La columna "Dep." indica las tareas que tienen que estar terminadas antes. Dentro de un sprint, las tareas sin dependencia mutua se pueden hacer en paralelo.
- **Hecho** (aplica a todas las tareas de código, además del criterio propio): CI en verde (lint, tipos, tests, import-linter, cliente Orval al día), textos en i18n, permisos declarados, auditoría verificada en las entidades de negocio y revisión de `revisor-codigo` sin bloqueantes.
- **Antes de construir cada módulo**, sus RF deben tener criterios de aceptación Dado/Cuando/Entonces (requisitos §4). Decidido (RC-12): lo escribe `documentador` en el sprint anterior (tareas S0.10, S1.12, S2.8, S4.8, S5.7 y S6.7). Si no está disponible, lo hace `backend-dev` en la primera tarea del módulo.
- **Puerta de revisión del usuario**: las decisiones del grupo A se tomaron el 2026-12-08 (`08-revision-coherencia.md` §5bis). Antes del sprint 0 el usuario solo debe aprobar los documentos y resolver lo que queda en la §6.
- **Restricción**: todo debe ser gratuito (ADR-025). Ninguna tarea puede introducir un servicio o librería de pago.

## 1. Fase 1 — MVP

### Sprint 0 — Cimientos y despliegue de prueba

| ID | Tarea | Agente | Dep. | Requisitos | Hecho cuando |
|---|---|---|---|---|---|
| S0.1 | Sistema de diseño y patrones: tema Mantine (colores AA), navegación (arquitectura §10), patrones de listado, ficha de documento con `LinesEditor`, barra de estado, diálogos de confirmación y conflicto, banner de arranque, login. Entrega `docs/07-diseno-ui.md` (+ `design/tokens.css`, `design/prototipo.html`) | disenador-ui | — | RNF-ACC-001..005 | Documento con wireframes de los 8 patrones (arquitectura §10) y tokens de tema. Contraste verificado |
| S0.2 | Monorepo: estructura de carpetas (§4), `docker-compose.yml` (postgres, api, web, mailpit), `Makefile`, `.env.example`, README con instalación en ≤ 5 comandos, `pnpm-workspace`, `uv` | despliegue | — | RNF-DEP-002, 005 | `git clone` + 4 comandos levantan api (`/health` responde 200) y web en local |
| S0.3 | CI `ci.yml`: Ruff, mypy, pytest con servicio postgres, ESLint, tsc, Vitest, build, import-linter, gitleaks, auditoría de dependencias | despliegue | S0.2 | RNF-DEP-007, RNF-SEG-007 | El PR de ejemplo pasa. Un secreto falso hace fallar gitleaks |
| S0.4 | Base del backend: app factory, `config.py` (pydantic-settings), structlog JSON con `request_id`, Problem Details y mapa de excepciones, UoW por petición, paginación, filtros y orden con listas blancas, exportación CSV en streaming, cabeceras de seguridad, `Cache-Control: no-store`, `/health` y `/health/ready` | backend-dev | S0.2 | RNF-DEP-006, RNF-REN-004 | Tests de unidad de paginación, errores y CSV. Logs sin cuerpos de petición |
| S0.5 | Convenciones de esquema y migración base: mixins (UUIDv7, auditoría, versión, tenant), rol de BD de la aplicación no propietario, triggers genéricos de inmutabilidad, `pg_trgm`. Tablas de core: companies, company_settings, users, memberships, roles, role_permissions, permissions, sessions, password_reset_tokens, fiscal_years, document_series, document_sequences, audit_log, domain_events, jobs | base-datos | S0.2 | R-01..R-14, RNF-AUD-003 | `alembic upgrade head` desde cero en local y CI. Tablas documentadas en `docs/06-modelo-datos.md` (sustituye al previsto `docs/esquema-core.md`). UPDATE en `audit_log` falla |
| S0.6 | Base del frontend: Vite + TS strict, Mantine con el tema de S0.1, React Router, TanStack Query, i18next (es), `http.ts` (CSRF, 401 → login, Problem Details → errores de campo), pipeline Orval, layout con menú, `ServerWakeBanner`, ErrorBoundary, ESLint `jsx-a11y` + `i18next/no-literal-string` | frontend-dev | S0.1 (tema), S0.4 (OpenAPI) | RNF-I18N-001, RNF-ACC-005 | `pnpm dev` muestra el shell. Cliente generado desde `/openapi.json`. Test del mutator con MSW |
| S0.7 | Despliegue de prueba: proyecto Neon (rama main), servicio Render (Docker), proyecto Vercel con rewrite `/api/*`, `deploy.yml` (migraciones con URL directa y deploy hook), HTTPS y cabeceras/CSP en `vercel.json`. Documentar los límites reales en `docs/operacion/despliegue.md` | despliegue | S0.3, S0.4, S0.5, S0.6 | RNF-DEP-001, 003, RNF-SEG-003 | La URL pública muestra el shell, `/api/v1/health` responde a través de Vercel y la BD persiste tras un redespliegue |
| S0.8 | Backup `backup.yml` (pg_dump cifrado con `age`, retención de 14 días) y **primera prueba de restauración** en rama de Neon y en local. Escribir `docs/operacion/backup-restauracion.md` | despliegue | S0.7 | RNF-BCK-001..004 | Un backup del cron aparece como artifact y se ha restaurado una vez siguiendo el documento |
| S0.9 | Revisión de cimientos | revisor-codigo | S0.4–S0.6 | — | Informe sin bloqueantes |
| S0.10 | Criterios de aceptación Dado/Cuando/Entonces del Núcleo (RF-NUC-*) (RC-12) | documentador | — | RF-NUC del MVP | Documento añadido a requisitos antes de S1 |

### Sprint 1 — Núcleo: identidad, permisos, auditoría y numeración

| ID | Tarea | Agente | Dep. | Requisitos | Hecho cuando |
|---|---|---|---|---|---|
| S1.1 | Autenticación: login con Argon2id, sesiones en servidor (inactividad de 30 min y absoluta de 12 h), cookies, CSRF por doble envío, bloqueo tras 5 fallos, limitador por IP, logout, `/auth/me`, cambio de empresa activa | backend-dev | S0.5 | RF-NUC-001, RNF-SEG-001, 002, 008 | Tests: bloqueo, caducidad por inactividad, CSRF rechazado, invalidación al desactivar, ausencia de contraseñas en logs |
| S1.2 | Recuperación de contraseña: tokens de un solo uso de 1 h, correo vía job (Mailpit en local), cambio de contraseña propio, enlace generado por el admin si no hay SMTP | backend-dev | S1.1 | RF-NUC-010 | Tests: token reutilizado o caducado → 400. `forgot` responde 202 siempre |
| S1.3 | Contexto multiempresa: `tenancy.py` (filtro automático e inserción de `company_id`), helper `tenant_sql()`, **arnés de tests de aislamiento** con dos empresas reutilizable por todos los módulos | backend-dev | S1.1 | RNF-SEG-006 | Un endpoint de ejemplo pasa la suite. Un test que omite el filtro queda detectado |
| S1.4 | RBAC: catálogo de permisos por módulo, siembra de roles predefinidos según la matriz (ADR-008), dependencia `require()`, test de "toda ruta declara permiso", API de roles y permisos | backend-dev | S1.1 | RF-NUC-003, RNF-SEG-004 | Una ruta sin permiso hace fallar CI. Roles sembrados al crear una empresa |
| S1.5 | Auditoría: captura en `before_flush`, entradas explícitas de acciones, máscaras, `GET /audit-logs` con filtros y exportación | backend-dev | S0.5 | RF-NUC-008, 009, RNF-AUD-001 | Un cambio en un usuario genera diff `[old, new]`. Sin endpoints de escritura. Test de inmutabilidad |
| S1.6 | Numeración: `shared/numbering.py` con `FOR UPDATE`, API de series, ejercicios fiscales, regla de fecha no anterior | backend-dev | S0.5 | RF-NUC-006 | Test de concurrencia (20 hilos confirmando): números consecutivos sin huecos y rollback sin consumo |
| S1.7 | Usuarios, empresa y ajustes: CRUD de usuarios, desactivar o activar, desbloquear, asignar roles por empresa; empresa actual, logo (bytea), ajustes de formato, zona horaria y sesión; `POST /companies` (setup); seed inicial (admin + empresa demo) | backend-dev | S1.4, S1.5 | RF-NUC-002, 004, 007 | Contratos de `03-api.md` §1 implementados y probados |
| S1.8 | Frontend del núcleo: login, recuperar y restablecer contraseña, `SessionContext`, caducidad de sesión, `PermissionGate`, menú por permisos, pantallas de Usuarios, Roles (matriz de permisos), Empresa, Ajustes, Series, Ejercicios y Auditoría (listado con filtros) | frontend-dev | S0.6, S1.1–S1.7 | RF-NUC-001..010 (UI), RNF-ACC-004 | Flujo login → shell → logout con Playwright. Formularios operables con teclado |
| S1.9 | `DataTable` compartido: paginación, orden y filtros en servidor sincronizados con la URL (`useListParams`), exportación, teclado y estados vacío y error | frontend-dev | S0.6 | RNF-REN-004, RNF-ACC-002 | Tests de componente. Navegable sin ratón |
| S1.10 | Revisión de seguridad del diseño de autenticación (sesiones, CSRF, bloqueo, recuperación, cabeceras) | seguridad-pentest | S1.1, S1.2, S0.7 | RNF-SEG-* | Informe. Hallazgos altos corregidos |
| S1.11 | Revisión de código del sprint | revisor-codigo | S1.1–S1.9 | — | Sin bloqueantes |
| S1.12 | Criterios de aceptación Dado/Cuando/Entonces de Maestros (RF-MAE-*) (RC-12) | documentador | — | RF-MAE del MVP | Documento añadido a requisitos antes de S2 |
| S1.13 | Auditoría a largo plazo (ADR-026, RC-11): `audit_log` particionada por año (con `base-datos`), job de mantenimiento que exporta comprimido y cifrado las particiones de más de 12 meses a almacenamiento gratuito (artifacts de GitHub u otro) y las retira de la BD; procedimiento de recuperación documentado en `docs/operacion/` | base-datos + despliegue | S1.5, S0.8 | RNF-AUD-001, RNF-DEP-001 | Una partición antigua de prueba se exporta, se verifica (descarga y descifrado) y se elimina de la BD. La app solo consulta los últimos 12 meses |

### Sprint 2 — Maestros

| ID | Tarea | Agente | Dep. | Requisitos | Hecho cuando |
|---|---|---|---|---|---|
| S2.1 | Esquema de maestros: partners (+ addresses, contacts, bank_accounts), product_categories (path), products, product_taxes, uom_categories, uoms, taxes, currencies (ISO global), company_currencies, exchange_rates, payment_terms (+ lines), payment_methods; índices trigram y unicidades R-13/R-14 | base-datos | S0.5 | RF-MAE-001..008, 012, 013 | Migración aplicada. Borrar un producto referenciado falla por FK |
| S2.2 | `shared/money.py`: redondeo, cálculo de líneas, desglose por impuesto, precios con impuestos incluidos (ADR-012). Batería de casos de tabla compartida (JSON) para reutilizar en el frontend | backend-dev | S0.4 | RNF-AUD-003, SA-04 | ≥ 40 casos (incluidos IVA + RE, retención negativa, descuentos, impuestos incluidos) en verde |
| S2.3 | API de clientes y proveedores (partner unificado, aviso o bloqueo de NIF, IBAN mod-97, `enable-supplier`/`enable-customer`, desactivar, borrar con `HAS_DEPENDENCIES`) | backend-dev | S2.1, S1.3, S1.4 | RF-MAE-001, 002, 003, 013 | Contratos de §2.1, suite de aislamiento y auditoría verificadas |
| S2.4 | API de productos, categorías (árbol, ciclo prohibido), unidades (ratio, bloqueo si se han usado), impuestos (vigencia, bloqueo de tasa usada), monedas y tipos de cambio, condiciones y métodos de pago (simulación de vencimientos) | backend-dev | S2.1 | RF-MAE-004..008, 012 | Contratos de §2.2–2.6. `lookup` por código de barras |
| S2.5 | Seeds: catálogo ISO de monedas, unidades básicas (unidad, kg, l, m, caja12), impuestos de ejemplo (IVA 21/10/4/0, RE), condiciones (contado, 30, 30/60), métodos; datos demo (20 clientes, 10 proveedores, 100 productos) | base-datos | S2.3, S2.4 | RNF-DEP-004 | `make seed` idempotente |
| S2.6 | `shared/lib/money.ts` replicando el cálculo con `big.js`, que pasa la batería de S2.2. Componentes `MoneyInput`, `DecimalInput` y `PartnerSelect`/`ProductSelect` con búsqueda en servidor | frontend-dev | S2.2 | RNF-I18N-002 | Los mismos casos de tabla dan el mismo resultado |
| S2.7 | Pantallas de maestros: Clientes y Proveedores (direcciones, contactos y cuentas en pestañas), Productos (imagen, impuestos), Categorías (árbol), Unidades, Impuestos, Monedas y tipos, Condiciones y métodos de pago | frontend-dev | S2.3, S2.4, S1.9 | RF-MAE-* (UI) | E2E: crear un cliente con dos direcciones y un producto. Aviso de NIF duplicado visible |
| S2.8 | Criterios de aceptación de Inventario y Compras (Dado/Cuando/Entonces) | documentador (o backend-dev) | — | RF-INV, RF-COM del MVP | Documento añadido a requisitos |
| S2.9 | Revisión de código del sprint | revisor-codigo | S2.1–S2.7 | — | Sin bloqueantes |

### Sprint 3 — Inventario

| ID | Tarea | Agente | Dep. | Requisitos | Hecho cuando |
|---|---|---|---|---|---|
| S3.1 | Esquema de inventario: warehouses, stock_moves (inmutable, trigger), stock_levels, product_costs, stock_reservations, inventory_adjustments (+ lines) | base-datos | S2.1 | RF-INV-001, 003, 004, 005, 007 | UPDATE en `stock_moves` falla. Índices para el kardex `(company_id, product_id, date, id)` |
| S3.2 | `inventory.public`: `receive_stock`, `issue_stock`, `adjust_stock`, `reserve`, `release`, `consume_reservation` con bloqueo ordenado, coste medio por empresa, control de negativo por almacén y evento `StockMoveRecorded` | backend-dev | S3.1, S2.2 | RF-INV-003, 004, 009, 012, RNF-AUD-002 | Tests de coste medio (secuencias entrada/salida/entrada, stock ≤ 0), negativo bloqueado o permitido, concurrencia sin interbloqueo, integridad saldo = Σ movimientos |
| S3.3 | API de almacenes, stock (existencias, reservado, disponible, pendiente de recibir; este último devuelve 0 hasta S4), movimientos, kardex con saldo acumulado y valor, ajustes (borrador, confirmar con permiso `approve`, motivo obligatorio), integrity-check | backend-dev | S3.2 | RF-INV-001, 005, 006, 007 | Contratos de §3. Listado de stock con 50.000 productos sintéticos en < 2 s en local |
| S3.4 | `LinesEditor` compartido: rejilla editable con teclado, alta por código o búsqueda, unidad, descuento, impuestos, totales en vivo con `money.ts`, errores de servidor por línea (`lines[i].field`) | frontend-dev | S2.6 | RNF-ACC-002, 004 | Tests de componente. 100 líneas sin lag perceptible |
| S3.5 | Pantallas de inventario: Almacenes, Stock (filtros), Kardex por producto, Ajustes (con diálogo de confirmación) | frontend-dev | S3.3, S1.9 | RF-INV-* (UI) | E2E: ajuste positivo → stock y kardex correctos |
| S3.6 | Revisión de código | revisor-codigo | S3.1–S3.5 | — | Sin bloqueantes |

### Sprint 4 — Compras (+ esquema de tesorería mínima)

| ID | Tarea | Agente | Dep. | Requisitos | Hecho cuando |
|---|---|---|---|---|---|
| S4.1 | Esquema de compras: purchase_orders (+ lines con qty_received/invoiced), purchase_receipts (+ lines), supplier_invoices (+ lines, taxes, installments), índice único de número de proveedor. Esquema de tesorería: payments, payment_allocations. Triggers de inmutabilidad de facturas confirmadas | base-datos | S3.1 | RF-COM-002, 005, 006, 008, 011 | Migración aplicada. Factura de proveedor duplicada rechazada por la BD |
| S4.2 | Órdenes de compra: CRUD de borrador, confirmar, anular, cerrar, pending-lines; "pendiente de recibir" conectado al stock | backend-dev | S4.1 | RF-COM-002, RF-INV-005 | Contratos de §5.1 |
| S4.3 | Recepciones: crear desde la orden (parcial), validar → `receive_stock` con coste de la línea neto en unidad base, actualizar `qty_received` y el estado de la orden | backend-dev | S4.2, S3.2 | RF-COM-005, RF-INV-009 | Test: dos recepciones a precios distintos → coste medio correcto. Atomicidad (fallo a mitad → nada persiste) |
| S4.4 | Facturas de proveedor: directa y generada desde orden o recepción, confirmar (número interno, vencimientos, instantánea, evento `SupplierInvoiceConfirmed`), anular sin pagos | backend-dev | S4.2, S1.6 | RF-COM-006, 008 | Contratos de §5.3. Test de contrato del payload del evento |
| S4.5 | Pantallas: Órdenes de compra, Recepciones (desde la orden con cantidades pendientes), Facturas de proveedor, panel "Documentos relacionados" (endpoint `related` de S4.6) | frontend-dev | S4.2–S4.4, S3.4 | RF-COM-* (UI) | E2E flujo 6.2 pasos 2-5 |
| S4.6 | Endpoint `GET /documents/{type}/{id}/related` (compras e inventario; ampliable) | backend-dev | S4.3 | Principio de trazabilidad | Navega orden ↔ recepción ↔ factura ↔ movimientos |
| S4.7 | Revisión de código | revisor-codigo | S4.1–S4.6 | — | Sin bloqueantes |
| S4.8 | Criterios de aceptación Dado/Cuando/Entonces de Ventas I: presupuestos, pedidos y albaranes (RC-12) | documentador | — | RF-VEN-001..006 | Documento añadido a requisitos antes de S5 |

### Sprint 5 — Ventas I: presupuestos, pedidos, albaranes y PDF

| ID | Tarea | Agente | Dep. | Requisitos | Hecho cuando |
|---|---|---|---|---|---|
| S5.1 | Esquema de ventas: sales_quotes, sales_orders, sales_deliveries, sales_invoices (+ lines, taxes, installments), FKs línea a línea, triggers de inmutabilidad | base-datos | S4.1 | RF-VEN-001..009, 015 | Migración aplicada |
| S5.2 | Presupuestos: CRUD, enviar, aceptar, rechazar, reabrir, anular, `expired` calculado, duplicar, convertir a pedido | backend-dev | S5.1, S2.2 | RF-VEN-001, 002, 003 | Contratos de §4.1. Vínculo `quote_id` y `quote_line_id` |
| S5.3 | Pedidos: CRUD, confirmar con reserva (parcial), reintentar reserva, anular liberando reservas, estados derivados de entrega y facturación, pending-lines | backend-dev | S5.2, S3.2 | RF-VEN-004, RF-INV-005 | Test: reserva parcial cuando falta stock. Disponible actualizado |
| S5.4 | Albaranes: crear desde el pedido (parcial), validar → `issue_stock` a coste medio y consumo de la reserva, `qty_delivered`, `INSUFFICIENT_STOCK` por línea | backend-dev | S5.3 | RF-VEN-006, RF-INV-012 | Test de flujo con entregas parciales e integridad del stock |
| S5.5 | Infraestructura de PDF: WeasyPrint en la imagen Docker, CSS común, plantillas de presupuesto, pedido y albarán, textos en `locales/`, formatos de empresa | backend-dev | S5.2 | RF-VEN-011 | PDF de 100 líneas en < 3 s y < 300 MB de pico en el contenedor Render (riesgo RK-08) |
| S5.6 | Pantallas: Presupuestos, Pedidos (estado de reserva por línea), Albaranes; acciones de la barra de estado; abrir PDF | frontend-dev | S5.2–S5.5, S3.4 | RF-VEN-* (UI) | E2E flujo 6.1 pasos 1-4 |
| S5.7 | Criterios de aceptación de facturación, rectificativas y cobros | documentador (o backend-dev) | — | RF-VEN-007..009, 015 | Documento añadido a requisitos |
| S5.8 | Revisión de código | revisor-codigo | S5.1–S5.6 | — | Sin bloqueantes |

### Sprint 6 — Ventas II: facturas, rectificativas, cobros y pagos

| ID | Tarea | Agente | Dep. | Requisitos | Hecho cuando |
|---|---|---|---|---|---|
| S6.1 | Facturas de venta: directa y `generate` (desde pedidos o albaranes, parcial y agrupada por cliente), borrador editable o borrable, confirmar (numeración sin saltos, regla de fecha, instantánea, vencimientos según la condición, evento `SalesInvoiceConfirmed`), inmutabilidad | backend-dev | S5.4, S1.6 | RF-VEN-007, 008, 009 | Test: agrupar 3 albaranes en 1 factura. PATCH sobre una confirmada → 409. Trigger impide UPDATE directo |
| S6.2 | Rectificativas: total o parcial, serie propia, efecto sobre el pendiente del original, evento `SalesCreditNoteConfirmed` | backend-dev | S6.1 | RF-VEN-009 | Contratos de §4.4 |
| S6.3 | Tesorería mínima: cobros y pagos con asignaciones, validaciones (no superar el pendiente, mismo tercero y moneda), anulación, `PayableDocumentPort` implementado por ventas y compras, estados de cobro y pago derivados (`overdue` por vencimientos), `open-items`, eventos | backend-dev | S6.1, S4.4 | RF-VEN-015, RF-COM-011 | Tests: cobro parcial → `partial`; vencido → `overdue`; anulación reabre el pendiente |
| S6.4 | PDF de factura y rectificativa (desglose de impuestos, vencimientos, marca de agua en borrador) | backend-dev | S5.5, S6.1 | RF-VEN-011 | Revisión visual con datos demo |
| S6.5 | Pantallas: Facturas de venta (generar desde pedido o albaranes con selección de líneas), rectificativa, Cobros y Pagos (asignación sobre partidas abiertas), estado de cobro en listados y filtros con exportación CSV | frontend-dev | S6.1–S6.4 | RF-VEN-007..009, 015, 018, RF-COM-011 | E2E flujo 6.1 paso 5 y cobro. Filtros por estado, cliente, fechas e importe |
| S6.6 | Revisión de código | revisor-codigo | S6.1–S6.5 | — | Sin bloqueantes |
| S6.7 | Criterios de aceptación Dado/Cuando/Entonces de Informes y dashboard (RC-12) | documentador | — | RF-INF del MVP | Documento añadido a requisitos antes de S7 |

### Sprint 7 — Dashboard, informes, endurecimiento y salida del MVP

| ID | Tarea | Agente | Dep. | Requisitos | Hecho cuando |
|---|---|---|---|---|---|
| S7.1 | Dashboard (`/dashboard`, KPIs filtrados por permiso, `computed_at` y definición) e informe de ventas por cliente, producto, categoría y vendedor con exportación CSV | backend-dev | S6.3 | RF-INF-001, 003 | Contratos de §7. Informe de 1 año sintético en < 10 s |
| S7.2 | Pantallas: Inicio por rol (KPIs con tooltip y enlace a listado filtrado) e Informe de ventas (tabla y gráfico) | frontend-dev | S7.1 | RF-INF-001, 003 | Cada rol ve solo sus KPIs |
| S7.3 | Tests de flujo completos: API (6.1 pasos 1-5 + cobro y 6.2 pasos 1-5 + pago) con integridad del stock y comprobación del payload de eventos; Playwright E2E en `e2e.yml` | backend-dev + frontend-dev | S6.5 | RNF-DEP-007 | Ambos flujos en verde en CI |
| S7.4 | Prueba de carga con datos sintéticos S-05 (50.000 productos, 200.000 documentos) en local: p95 de listados < 2 s y confirmación de 100 líneas < 3 s. Ajuste de índices | base-datos + backend-dev | S7.1 | RNF-REN-001, 002, 003 | Informe con cifras medidas. Índices añadidos por migración |
| S7.5 | Revisión de accesibilidad (WCAG AA en pantallas principales, teclado, foco, contraste) | disenador-ui + frontend-dev | S7.2 | RNF-ACC-001..004 | Checklist completada. axe sin errores críticos |
| S7.6 | Revisión de seguridad completa OWASP Top 10 y ASVS N1, incluido el aislamiento multiempresa y el control de acceso por endpoint | seguridad-pentest | S7.3 | RNF-SEG-005, 006 | Informe. Hallazgos altos y críticos corregidos |
| S7.7 | Operación: vigilancia del tamaño de la BD, `system-status`, segunda prueba de restauración con datos reales del MVP, documentar límites y procedimiento de arranque | despliegue | S7.3 | RNF-BCK-002, 003, RNF-DEP-001 | Restauración probada (RTO medido). Documentación actualizada |
| S7.8 | Revisión final y etiqueta `v0.1.0` | revisor-codigo | S7.1–S7.7 | — | **Criterio de salida del MVP** (requisitos §8) cumplido |

## 2. Fase 2 — Contabilidad, tesorería y control

Orden recomendado (cada bloque es aproximadamente un sprint). La contabilidad va primero porque los eventos del MVP ya están acumulándose.

| Sprint | Bloque | Agentes | Dep. | Requisitos |
|---|---|---|---|---|
| S8 | Plan de cuentas (plantillas PGC PYMES y genérica cargables por CSV), ejercicios y periodos, diarios, asientos manuales (cuadre, inmutabilidad, reversión), cuentas por defecto (`AccountMapping`); `ledger_account_code` → FK | base-datos, backend-dev, frontend-dev | MVP | RF-CON-001, 002, 003, 008, 014 |
| S9 | Suscriptores de eventos → asientos automáticos de facturas de venta y proveedor y de cobros y pagos; backfill de eventos del MVP; cierre y reapertura de periodo con auditoría | backend-dev, frontend-dev | S8 | RF-CON-004, 005, 006, 015 |
| S10 | Informes contables: diario, mayor, sumas y saldos, balance, PyG comparativa, liquidación de impuestos; exportación CSV y PDF | backend-dev, frontend-dev, base-datos (rendimiento) | S9 | RF-CON-009..013, RF-INF-006 |
| S11 | Tesorería completa: cuentas bancarias, anticipos, vencimientos, antigüedad de saldos, importación de extracto CSV con mapeo, conciliación con sugerencias, anulación con contraasiento | backend-dev, frontend-dev | S9 | RF-TES-001..007, 009, 010 |
| S12 | **Multiempresa con interfaz** (crear empresas, selector) + **RLS** (si se aprueba PD-01) + nueva pasada de la suite de aislamiento; adjuntos (S3/R2, `StorageBackend`); importación y exportación CSV de maestros con informe por fila (jobs); exportación de datos de un tercero (RGPD) | base-datos, backend-dev, frontend-dev, despliegue, seguridad-pentest | S8 | RF-NUC-005, 012, 014, RNF-SEG-006, ADR-023 |
| S13 | Control comercial: tarifas y precio por cliente, descuento global, multimoneda en documentos, límite de crédito con aprobación, solicitudes de compra con aprobación, orden de compra por importe, control de tres vías, devoluciones de cliente y a proveedor, PDF y correo de la orden de compra | backend-dev, frontend-dev | S9 | RF-MAE-009, 011, RF-VEN-005, 010, 013, 016, RF-COM-001, 003, 004, 007, 009, 010 |
| S14 | Inventario avanzado: ubicaciones, transferencias, reglas de mínimo y máximo con alerta (sustituye el KPI de F1), valoración a fecha; informes de compras y stock; KPIs financieros con hora de cálculo | backend-dev, frontend-dev | S11 | RF-INV-002, 008, 010, 011, RF-INF-002, 004, 005, 009 |
| S15 | Endurecimiento F2: E2E de cierre mensual (6.3), pentest, prueba de restauración, revisión | seguridad-pentest, revisor-codigo, despliegue | S8–S14 | Criterio de salida de F2 |

## 3. Fase 3 — RRHH, CRM y refinamientos

| Sprint | Bloque | Agentes | Requisitos |
|---|---|---|---|
| S16 | RRHH I: empleados (datos sensibles con permiso propio y enmascarados en auditoría), departamentos, tipos y asignaciones de ausencia, solicitud y aprobación con saldo, calendario con solapes, autoservicio | base-datos, backend-dev, frontend-dev, seguridad-pentest | RF-RRH-001..006 |
| S17 | RRHH II: nómina básica (conceptos, validar, pagar), PDF de nómina, visibilidad solo de las propias | backend-dev, frontend-dev | RF-RRH-007, 008 |
| S18 | CRM: leads, conversión a cliente, oportunidades, etapas y kanban, presupuesto desde oportunidad (ganada al aceptarse), actividades, "mis pendientes", informe de embudo | base-datos, backend-dev, frontend-dev, disenador-ui (kanban) | RF-CRM-001..008 |
| S19 | Refinamientos: 2FA TOTP, notificaciones internas, búsqueda global, envío de PDF por correo, lector de código de barras, inventario físico, asientos de inventario, cierre de ejercicio, previsión de tesorería, márgenes, anonimización (RGPD) | backend-dev, frontend-dev, seguridad-pentest | RF-NUC-011, 013, 015, RF-VEN-012, RF-INV-015, 017, RF-CON-007, 016, RF-TES-008, RF-INF-007 |
| S20 | Endurecimiento F3 | revisor-codigo, seguridad-pentest, despliegue | — |

## 4. Fase 4 — Opcionales

Bloques independientes, en el orden que el usuario prefiera: proyectos y partes de horas con facturación y rentabilidad (RF-PRY-001..005); lotes y números de serie (RF-INV-013, 014); variantes (RF-MAE-010); facturas recurrentes (RF-VEN-014, usa cron); nómina contabilizada (RF-RRH-009); fichaje (RF-RRH-010); documentos del empleado (RF-RRH-011); diferencias de cambio (RF-CON-017); informes guardados (RF-INF-008).

## 5. Ruta crítica del MVP

```mermaid
flowchart LR
  S0_5[S0.5 Esquema core] --> S1_1[S1.1 Auth] --> S1_3[S1.3 Tenancy] --> S2_3[S2.3 Terceros]
  S0_5 --> S1_6[S1.6 Numeración]
  S2_1[S2.1 Esquema maestros] --> S3_1[S3.1 Esquema inventario] --> S3_2[S3.2 inventory.public]
  S2_2[S2.2 money.py] --> S3_2
  S3_2 --> S4_3[S4.3 Recepciones] --> S4_4[S4.4 Fact. proveedor]
  S3_2 --> S5_3[S5.3 Pedidos+reservas] --> S5_4[S5.4 Albaranes] --> S6_1[S6.1 Facturas venta]
  S1_6 --> S6_1
  S6_1 --> S6_3[S6.3 Cobros/pagos]
  S4_4 --> S6_3
  S6_3 --> S7_3[S7.3 Tests de flujo] --> S7_8[S7.8 Salida MVP]
  S2_6[S2.6 money.ts] --> S3_4[S3.4 LinesEditor] --> S4_5[S4.5 UI Compras]
  S3_4 --> S5_6[S5.6 UI Ventas I]
```

## 6. Decisiones pendientes antes del sprint 0

Resueltas el 2026-12-08 (ver `08-revision-coherencia.md` §5bis; ADR-002, 006, 007, 010, 011, 012, 017, 019 y 020 aceptados): lenguaje del backend, sesiones, multiempresa (RLS se decide al abrir S12), numeración, coste medio por empresa, impuestos por documento, plataformas (solo demo/uso personal, backups en artifacts, plan B gratuito sin montar), quién registra cobros y pagos, y terceros unificados.

Tareas que siguen pendientes (no son decisiones):
1. RC-10: ejecutar `db/schema.sql`, `seed.sql` y `checks.sql` (Docker o PostgreSQL local) antes de S0.5. Aún no se ha hecho.
2. RC-19: al crear el proyecto Neon (S0.7), comprobar `pg_trgm`, `btree_gist`, la ventana de restauración y el límite de almacenamiento; decidir `btree_gin`.
3. RC-12: tareas de criterios de aceptación S0.10, S1.12, S4.8 y S6.7 (más S2.8 y S5.7, ya existentes), a cargo de `documentador`.

Siguen en revisión por el usuario (sin decisión del grupo A): ADR-018 (fiscalidad genérica con plantilla PGC; sin VeriFactu), ADR-021 (interpretaciones del MVP), PD-02 (guardar el PDF de la factura al confirmar) y dónde guardar a largo plazo el archivo exportado de auditoría, ya que los artifacts de GitHub caducan (ADR-026).
