> Estado: BORRADOR — pendiente de revisión del usuario

# ERP para PyME — Revisión de coherencia entre documentos

Versión 0.1 · 2026-12-08 · Cruza `01` a `07`, `db/schema.sql`, `db/seed.sql`, `db/checks.sql`, `db/docker-compose.yml`, `design/tokens.css` y `design/prototipo.html`.

Este documento consolida y deduplica las incoherencias y decisiones pendientes de: `06-modelo-datos.md` §12 (15), `07-diseno-ui.md` §13 (I-01..I-16, D-01..D-09), `05-plan-desarrollo.md` §6 (12 decisiones), `02-arquitectura.md` §13 (RK/PD) y `01-requisitos.md` §10 (preguntas 1-10, S-09), más las que aparecen al cruzar los documentos (marcadas **Nueva**).

Nada de lo de aquí está decidido. La columna **Recomendación** es una propuesta para que el usuario apruebe o cambie.

## 1. Resumen

| Grupo | Puntos | Bloquean el MVP |
|---|---|---|
| A. Bloquean el sprint S0/S1 | 19 (RC-01 a RC-19) | Sí |
| B. Bloquean un sprint posterior del MVP (S2 a S7) | 10 (RC-20 a RC-29) | Sí, en el sprint indicado |
| C. No bloquean | 10 (RC-30 a RC-39) | No |
| **Total** | **39** | **29** |

Además, la §4 recoge los puntos ya resueltos por el autor del documento original y que no requieren decisión.

Leyenda de "Bloquea": `S0/S1` = hay que decidirlo antes de empezar S0 o durante S1; `Sn` = antes de ese sprint; `No` = se puede construir con la recomendación y revisar después.

## 2. Tabla consolidada

### A. Bloquean S0/S1

| ID | Origen | Documentos | Descripción | Opciones | Recomendación | Bloquea |
|---|---|---|---|---|---|---|
| RC-01 | Plan §6.1, ADR-002 ⚠ | 02, 04, 05 | Lenguaje del backend. Es difícil de revertir. | (a) Python + FastAPI. (b) NestJS/TypeScript. | (a). `Decimal` nativo, OpenAPI → Orval. | S0 |
| RC-02 | Plan §6.2, ADR-006 ⚠ | 02, 03, 04 | Sesiones en servidor con cookie y mismo origen; la empresa activa vive en la sesión (todas las pestañas comparten empresa). | (a) Sesión en servidor. (b) JWT. | (a), como está en `03` §1.1 y `sessions` del esquema. | S1.1 |
| RC-03 | Plan §6.3, ADR-007 ⚠, PD-01, Q3 | 01, 02, 04, 06 | Multiempresa con `company_id` desde el inicio (ya en el esquema, con FKs compuestas). Falta decidir RLS de PostgreSQL en F2 como cuarta capa. | (a) `company_id` ya, RLS en F2. (b) Sin multiempresa hasta F2. (c) RLS desde el MVP. | (a). La RLS se decide al abrir S12. | S0.5 |
| RC-04 | Plan §6.4, ADR-010 ⚠, PD-03, Q4 | 01, 02, 04, 06 | Numeración sin saltos por serie y ejercicio; facturas numeradas al confirmar; serie propia para rectificativas (`sales_credit_note`). Falta saber si una norma exige series distintas por tipo de rectificación. | (a) Sin saltos, serie propia. (b) Numeración interna simple. | (a). Si no hay norma concreta, no se separan más series. | S1.6 |
| RC-05 | Plan §6.5, ADR-011 ⚠ | 02, 04, 06 | Coste medio por empresa (no por almacén). Sin revalorización por diferencias de factura en el MVP (RK-05). | (a) Por empresa. (b) Por almacén. | (a). Está en `product_costs` del esquema. | S0.5 |
| RC-06 | Plan §6.6, ADR-012 ⚠, Q7 | 01, 03, 04 | Impuestos calculados por documento, con algoritmo para precios con impuestos incluidos. Se asume que sí hay IVA incluido (`prices_include_tax`). | (a) Cálculo por documento. (b) Por línea. | (a). Mantener `tax_rounding` configurable (ver RC-37). Validar con la batería S2.2. | S0.5 |
| RC-07 | Plan §6.10, ADR-020 ⚠ | 03, 04, 06 | Terceros unificados: una tabla `partners` con `is_customer`/`is_supplier`. | (a) Unificados. (b) Tablas separadas. | (a). | S0.5 |
| RC-08 | Plan §6.7, ADR-017, PD-04, RK-01..03, Q6 | 01, 02, 04, 05 | Plataformas gratuitas. Vercel Hobby es solo uso no comercial. Neon Free: 1 GB. Render se duerme (~1 min). Falta decidir proveedor de backups (artifacts o B2), plan B (Oracle Always Free o local) y si se monitoriza la disponibilidad. | (a) Vercel + Render + Neon. (b) Todo local/VM propia. (c) Netlify/Cloudflare Pages. | (a) para demo y uso personal. Backups en artifacts. Plan B documentado, sin montarlo. Si se usa en una empresa real, pasar a (c) o (b). | S0.7 |
| RC-09 | **Nueva** | 02 §4, 05 S0.2/S0.5, 06 §9, db/ | Hay dos fuentes del esquema. `db/schema.sql` (monolítico, 64 tablas) frente al plan, que crea tablas por sprint con Alembic (S0.5, S2.1, S3.1, S4.1, S5.1). El monorepo de `02` §4 no incluye `db/` ni `design/`, y define un `docker-compose.yml` en la raíz (postgres, api, web, mailpit) mientras que existe `db/docker-compose.yml` solo con postgres. | (a) `schema.sql` como referencia; las migraciones Alembic se generan por sprint y un test compara `pg_dump --schema-only` (como dice `06` §9). (b) Partir `schema.sql` en la migración inicial. | (a). Mover `db/` a `apps/api/db/` o dejarlo en la raíz y declararlo en `02` §4; el compose de la raíz incluye `db/` como servicio. | S0.2, S0.5 |
| RC-10 | `06` §13 | 06, db/ | `schema.sql`, `seed.sql` y `checks.sql` **no se han ejecutado nunca**. Puede haber erratas. | Ejecutar `docker compose up` en `db/` y `checks.sql` (README §5). | Hacerlo antes de S0.5. Cualquier error se corrige en `schema.sql` y se anota en `06`. | S0.5 |
| RC-11 | `06` #14, RK-01, Q5 | 01, 02 §8.1, 06 §10 | Retención de auditoría de 5 años frente a 1 GB de Neon con el volumen S-05. Son incompatibles. | (a) Partición anual y archivado en frío. (b) Retención menor (p. ej. 12 meses en la BD). (c) Aceptar que S-05 no cabe y bajar el volumen objetivo. | (b)+(a): 12 meses en BD, resto exportado. Decidir antes de crear `audit_log` (S0.5/S1.5). | S1.5 |
| RC-12 | **Nueva** | 01 §4, 05 | Ningún RF tiene criterios Dado/Cuando/Entonces (`01` §4 lo promete antes de construir). El plan solo asigna a alguien Inventario/Compras (S2.8) y Facturación/Cobros (S5.7). Quedan sin tarea: Núcleo y Maestros (necesarios para S1 y S2), presupuestos, pedidos y albaranes (S5), informes (S7). | (a) `documentador` los escribe por módulo antes de cada sprint. (b) `backend-dev` en la primera tarea de cada módulo. | (a). Añadir tareas S0.10 (Núcleo), S1.12 (Maestros), S4.8 (Ventas I) y S6.7 (Informes) al plan. | S1 |
| RC-13 | `06` #12, I-02, I-11 + **Nueva** | 01 §3, 03, 05 S1.4, seed.sql | El seed de roles difiere de la matriz de `01` §3: (1) Almacén tiene `sales.delivery.*` y `purchasing.receipt.*` (ADR-008), la matriz le da solo lectura. (2) `masterdata.product.view_cost` no está en la matriz. (3) Ventas y Compras tienen `treasury.payment.create*` y la matriz da Tesorería solo a Admin/Contabilidad. (4) **Ventas no tiene `inventory.warehouse.view`**, pero crear un pedido exige elegir almacén (`GET /inventory/warehouses`). (5) Falta el permiso `core.user.export`, y `GET /users` es exportable (📤). (6) `GET /dashboard` pide solo sesión en `03` §7 pero el seed define `reporting.dashboard.view`. (7) Gerente tiene `inventory.adjustment.approve`, que la matriz no da (Inventario: L). | Para cada punto: ajustar la matriz o ajustar el seed. | Ajustar la matriz de `01` a ADR-008 (1, 2, 3, 7) y pedir a `base-datos` que añada `inventory.warehouse.view` a Ventas, `core.user.export` al catálogo y aclare el dashboard (4, 5, 6). | S1.4 |
| RC-14 | Plan §6.9, ADR-019, `06` #15, I-04 | 01, 03 §6, 04, 07 | Quién registra cobros y pagos en F1. Sin decisión, el seed (Ventas cobra, Compras paga) y la pantalla 7.17 divergen de la matriz. | (a) Ventas cobra y Compras paga (permisos `create_inbound/outbound`). (b) Solo Contabilidad y Admin. | (a), como en el seed y el diseño. Actualizar la matriz de `01`. | S1.4 |
| RC-15 | S-09, RF-NUC-010 | 01, 02 §2.2, 05 S1.2 | La recuperación de contraseña por correo exige SMTP en F1. | (a) SMTP gratuito (Brevo/Resend) en producción y Mailpit en local. (b) Solo enlace generado por el admin. | (a) con (b) como respaldo si no hay SMTP (ya previsto en `03` §1.2). | S1.2 |
| RC-16 | I-16 | 03 §1.1, 07 §5.12 | `MeOut.session.expires_at` no indica si es la caducidad absoluta (12 h) o la deslizante (30 min). El aviso de caducidad necesita la segunda. | (a) `expires_at` absoluta y el cliente calcula la inactividad con `idle_timeout_minutes`. (b) Añadir `idle_expires_at`. | (b), más simple y exacto: el servidor es quien sabe cuándo caduca. Cambia `03` §1.1. | S1.1 |
| RC-17 | I-10 | 02 §7.4, 07 SD-04, 05 S0.7 | La CSP `default-src 'self'` choca con Mantine, que usa `style` en línea y `<style>` con variables CSS. Un `nonce` no es viable con una SPA estática en Vercel (HTML sin servidor por petición). | (a) `style-src 'self' 'unsafe-inline'` y `script-src 'self'`. (b) Nonce vía proxy. | (a). Riesgo bajo (solo estilos). Fuentes autoalojadas (SD-04). Anotarlo en `02` §7.4 y `vercel.json`. | S0.7 |
| RC-18 | I-09, SD-04, SD-05 | 02 §2.1, 07 | El stack de `02` no lista `@mantine/spotlight`, `@mantine/hooks`, `@tabler/icons-react` ni `@fontsource-variable/inter`, que el diseño y el prototipo asumen. | (a) Añadirlos al stack. (b) Quitar paleta de comandos e iconos. | (a). Es edición de `02` §2.1 una vez aprobado. | S0.6 |
| RC-19 | `06` §13.5 y 6, §10 | 02 §11.2, 06 | Hay que comprobar que Neon Free admite `pg_trgm` y `btree_gist` (el esquema los usa), la ventana de restauración y el límite real de almacenamiento. Pendiente también decidir `btree_gin`. | Comprobar en la consola al crear el proyecto. | Hacerlo en S0.7, antes de aplicar migraciones. | S0.7 |

### B. Bloquean un sprint posterior del MVP

| ID | Origen | Documentos | Descripción | Opciones | Recomendación | Bloquea |
|---|---|---|---|---|---|---|
| RC-20 | Plan §6.8, ADR-018, Q1 | 01, 02, 04 | Fiscalidad genérica con plantilla PGC, sin VeriFactu ni localización oficial. Falta confirmar el país (afecta a impuestos de ejemplo, plantilla de plan de cuentas y PDF). | (a) España genérica (IVA 21/10/4/0, RE). (b) Otro país. | (a), como los seeds actuales. | S2.5 |
| RC-21 | `06` #1 + **Nueva** | 02 §3.3/§5.2, 05 S4.1/S5.1, 06 | (1) `payment_allocations` usa dos FKs (`sales_invoice_id`, `supplier_invoice_id`) en vez de polimórfico: `treasury` queda acoplado a ventas y compras a nivel de tabla. (2) El plan crea `payments` y `payment_allocations` en **S4.1**, pero `sales_invoices` no existe hasta **S5.1**; la FK no se puede crear. | (a) Ratificar las dos FKs y mover `payment_allocations` a S6 (o crear `sales_invoices` en S4.1). (b) Volver al polimórfico sin FK (pierde integridad). | (a) con `payment_allocations` en S6.3. `payments` puede quedarse en S4.1. | S4.1 |
| RC-22 | `06` #2, ADR-021.4 | 02 §8.4, 04, 06 | R-09 dice que las facturas confirmadas son inmutables, pero ADR-021.4 permite anular una de proveedor sin pagos. El esquema lo permite solo en `supplier_invoices`. | (a) Mantener la excepción. (b) Rectificativas de compra (F2) y no anular. | (a). | S4.4 |
| RC-23 | **Nueva** (RF-VEN-009) | 03 §4.4, 06, schema.sql | No existe mecanismo para aplicar una rectificativa a la factura original. `03` dice que "se registra como asignación de abono", pero `payment_allocations` exige un cobro (`payments`) y no hay tabla de aplicación de abonos. No se sabe cómo baja `amount_residual` del original ni cómo se liquida el abono si la factura ya estaba cobrada. | (a) Tabla `credit_allocations` (rectificativa → factura). (b) Generar un `payment` de tipo abono. (c) Dejar la rectificativa solo como documento y el efecto, manual, en F2. | (a). Definirlo en `06` y `03` antes de S5.1 (esquema de ventas). | S5.1/S6.2 |
| RC-24 | Plan §6.12, PD-02 | 02 §8.8, 04 ADR-016 | Guardar el PDF de la factura al confirmar (fidelidad legal) frente al límite de 1 GB (200.000 documentos al año × ~100 KB). | (a) No guardar; regenerar desde la instantánea del documento. (b) Guardar en BD. (c) Guardar en R2/B2 (F2). | (a) en el MVP (la instantánea R-10 ya congela los datos) y (c) en F2 con adjuntos. | S6.4 |
| RC-25 | Plan §6.11, ADR-021 (.1, .3, .5) | 01 RF-INF-001, 03 §7, 04 | Interpretaciones del MVP: KPI "productos bajo mínimo" = "sin stock disponible" en F1; albarán o recepción validados no se anulan (se corrige con ajuste); solo moneda base en F1. (.2 y .4 están en RC-13 y RC-22.) | Aceptar o adelantar RF-INV-011 (stock mínimo). | Aceptar. Etiquetar el KPI según `definition_key`. | S7.1 |
| RC-26 | I-07, D-09 | 03 §2.2/§4, 07 §5.8 | `DocListItem` no trae `due_date` ni `amount_residual`; `ProductListItem` no trae `uom_id` ni impuestos. El editor de líneas necesita impuestos y unidad por defecto; el listado de facturas necesita Pendiente y Vence. | (a) Ampliar los dos esquemas. (b) Pedir `GET /products/{id}` por cada línea. | (a). Cambio pequeño en `03`. | S3.4 |
| RC-27 | **Nueva** | 03 §4.2/§5.1, 06 schema, 07 §5.3 | Estados sin transición. (1) `sales_orders.status` admite `closed` y la UI lo muestra, pero la API de ventas no tiene `close`. (2) La UI ofrece "Cerrar" en una orden de compra `received`, pero `03` §5.1 solo permite `close` desde `confirmed` o `received_partial` (`409` en otro caso). | (1) Añadir `POST /sales/orders/{id}/close` o quitar `closed` del pedido de venta. (2) Permitir `close` desde `received` o quitar el botón. | (1) Quitar `closed` en el MVP (el pedido se completa por entrega y factura). (2) Quitar el botón de la UI. | S4.2/S5.3 |
| RC-28 | **Nueva** | 03 §4.1/§5.1, schema.sql | Motivos sin columna: `POST /sales/quotes/{id}/reject` acepta `reason` y `POST /purchases/orders/{id}/close` exige `reason`, pero `sales_quotes` y `purchase_orders` no tienen `reject_reason`/`close_reason` (solo `cancel_reason` en la orden). | (a) Añadir las columnas. (b) Dejar el motivo solo en `audit_log`. | (a) en la migración de ventas/compras (S4.1, S5.1). | S4.1/S5.1 |
| RC-29 | **Nueva** | 03 §2.2, schema.sql, 02 §11.2 | `PUT /products/{id}/image` (≤ 1 MB) no tiene dónde guardar: `products.image_url` es texto, el disco de Render es efímero y los adjuntos son F2. El logo sí va en `bytea`. | (a) `bytea` con límite (como el logo). (b) Sin imagen de producto en el MVP. (c) Almacenamiento externo en F2. | (b). La imagen no es crítica. Quitar el endpoint de F1 y la pestaña "Imagen" del diseño. | S2.4 |

### C. No bloquean el MVP

| ID | Origen | Documentos | Descripción | Opciones | Recomendación | Bloquea |
|---|---|---|---|---|---|---|
| RC-30 | I-03 | 01 S-04, 07 §10 | "Móvil: consulta y aprobaciones" pero en F1 no hay entidad de aprobación; "aprobar" es ejecutar `confirm`/`validate` con permiso `approve`. | (a) Interpretarlo así. (b) Esperar a F2 (`/approvals`). | (a). | No |
| RC-31 | I-05, SD-06, D-07 | 01 RF-NUC-015, 07 §4.2 | Búsqueda global (RF-NUC-015) es F3. F1 tendrá paleta de comandos en cliente (navegación y acciones). | Aceptar o quitarla. | Aceptar. | No |
| RC-32 | I-06 | 03 §7, 07 §7.2 | El dashboard solo tiene 4 KPIs. Un gráfico de evolución necesita `group_by=month` en `/reports/sales`. | Añadirlo o dejarlo para F2. | Dejarlo para F2. | No |
| RC-33 | I-08 | 03 §2.1, 07 §7.4 | No hay resumen del cliente (saldo, crédito). RF-VEN-005 (F2) lo necesitará. | `GET /customers/{id}/summary` ahora o en F2. | F2. | No |
| RC-34 | I-13 | 01 §3, 03 §1.6, 07 §5.7 | La auditoría solo la ve quien tenga `core.audit.view` (Admin, Gerente). Los demás ven un resumen derivado de la ficha. | (a) Mantenerlo. (b) Endpoint de historial por documento según el permiso `view` del tipo. | (a) en el MVP. | No |
| RC-35 | I-14 | 03 §4, 07 §5.3 | Solo las facturas tienen `DELETE` de borrador. Presupuestos, pedidos, albaranes, órdenes, recepciones y ajustes en borrador se anulan y consumen número (son documentos sin valor fiscal). | (a) Mantener "Anular". (b) `DELETE` de borradores sin número usado. | (a). | No |
| RC-36 | D-01..D-06, D-08, SD-01..SD-09 | 07 §0, §12.3 | Decisiones de diseño: azul `#1D5FC4` y menú azul marino; esquema oscuro y densidad; edición solo desde 1024 px; guardado manual con `Ctrl+S`; número previsto en el diálogo; atajos de una tecla desactivables; acciones masivas por documento desde el cliente; Inter autoalojada; Tabler Icons. | Validar con `design/prototipo.html`. | Aceptar todas. | No |
| RC-37 | **Nueva** | 03 §1.4, schema.sql, 04 ADR-012 | `company_settings.tax_rounding` (`document`/`line`) existe en el esquema, pero `SettingsOut` no lo expone ni `04` lo documenta. | Exponerlo o fijarlo en `document`. | Fijar `document` en el MVP; exponerlo si un país lo exige. | No |
| RC-38 | Q2, Q8, Q9, Q10 | 01 §10 | Preguntas de alcance sin respuesta: contabilidad en F2 (ya asumido), nómina contabilizada en F3 o F4, si Proyectos sigue en alcance, nivel de RGPD (ADR-023 asume lo mínimo). | Responder cuando se llegue a esas fases. | Mantener lo asumido. | No |
| RC-39 | **Nueva** | schema.sql, seed.sql, 07 §7.13 | Erratas menores en archivos que esta revisión no toca: `schema.sql` cita `db/docker-init/03-app-login.sql` (el archivo es `.sh`); el seed nombra el rol "Almacen" sin tilde (la matriz dice "Almacén"); el wireframe de recepción incluye el lector de códigos (RF-INV-017, F3). | Corregir en `schema.sql`/`seed.sql` (`base-datos`) y marcar el lector como F3 en `07`. | Corregir al validar el SQL (RC-10). | No |

## 3. Matriz de trazabilidad (RF del MVP)

Fuente de los RF: `01` §8. Endpoint: sección de `03-api.md`. Tabla: `db/schema.sql`. Pantalla: `07-diseno-ui.md`. **Hueco** = falta o es inconsistente; remite al punto de la §2.

| RF | Endpoint (`03`) | Tabla(s) | Pantalla (`07`) | Huecos |
|---|---|---|---|---|
| NUC-001 | §1.1 `/auth/login`, `/logout`, `/me` | `users`, `sessions` | 7.1 | RC-16 |
| NUC-002 | §1.2 `/users` | `users`, `user_company_memberships`, `membership_roles` | 7.18 | RC-13 (`core.user.export`) |
| NUC-003 | §1.3 `/roles`, `/permissions` | `roles`, `permissions`, `role_permissions` | 7.19 | RC-13, RC-14 |
| NUC-004 | §1.4 `/companies/current`, `/logo` | `companies` (logo en `bytea`) | 7.20 | — |
| NUC-006 | §1.5 `/document-series`, §1.4 `/fiscal-years` | `document_series`, `document_sequences`, `fiscal_years` | 7.20 | RC-04 |
| NUC-007 | §1.4 `/settings` | `company_settings`, `companies` | 7.20 | RC-37 |
| NUC-008 | (sin endpoint; captura interna) | `audit_log`, `domain_events` | — (visible vía 5.7) | RC-11 |
| NUC-009 | §1.6 `/audit-logs` | `audit_log` | §7.20 (Auditoría) | RC-34 |
| NUC-010 | §1.1 `/auth/password/*` | `password_reset_tokens` | 7.1, `/account/password` | RC-15 |
| MAE-001/002/003/013 | §2.1 `/customers`, `/suppliers`, `tax-id-check` | `partners`, `partner_addresses`, `partner_contacts`, `partner_bank_accounts` | 7.3, 7.4 (proveedores: mismo patrón) | RC-07 |
| MAE-004 | §2.2 `/products` | `products`, `product_taxes` | 7.5, 7.6 | RC-26, **RC-29 (imagen sin almacenamiento)** |
| MAE-005 | §2.2 `/product-categories` | `product_categories` | Solo ruta `/masters/categories` | Sin wireframe (usa `MasterForm`) |
| MAE-006 | §2.3 `/uoms` | `uom_categories`, `uoms` | Solo ruta | Sin wireframe |
| MAE-007 | §2.4 `/taxes` | `taxes` | Solo ruta | Sin wireframe; RC-20 |
| MAE-008 | §2.5 `/currencies` | `currencies`, `company_currencies`, `exchange_rates` | Solo ruta | Sin wireframe |
| MAE-012 | §2.6 `/payment-terms`, `/payment-methods` | `payment_terms`, `payment_term_lines`, `payment_methods` | Solo ruta (dos pestañas) | Sin wireframe |
| VEN-001/002/003 | §4.1 `/sales/quotes` | `sales_quotes`, `sales_quote_lines`, `sales_quote_line_taxes` | 7.7, 7.8 | **RC-28 (motivo de rechazo sin columna)** |
| VEN-004 | §4.2 `/sales/orders` | `sales_orders`, `sales_order_lines`, `stock_reservations` | 7.9 | **RC-27 (`closed` sin transición)** |
| VEN-006 | §4.3 `/sales/deliveries` | `sales_deliveries`, `sales_delivery_lines`, `stock_moves` | 7.10 | RC-25 |
| VEN-007/008 | §4.4 `/sales/invoices`, `/generate` | `sales_invoices`, `*_lines`, `*_taxes`, `*_installments` | 7.11 | — |
| VEN-009 | §4.4 `/confirm`, `/credit-note` | `sales_invoices` (`invoice_type`, `rectified_invoice_id`) | 7.11 (diálogo de rectificativa) | **RC-23 (no hay aplicación del abono)** |
| VEN-011 | `…/pdf` en presupuestos, pedidos, albaranes y facturas | (sin tabla; se genera) | Botón PDF en fichas | RC-24 |
| VEN-015 | §6 `/treasury/payments`, `/open-items` | `payments`, `payment_allocations` | 7.17 | RC-14, **RC-21 (orden de sprints)** |
| VEN-018 | `GET` de cada listado + `/export` | índices `ix_*_list` | 5.1 `DataTable` | RC-26, RC-13 |
| COM-002 | §5.1 `/purchases/orders` | `purchase_orders`, `purchase_order_lines` | 7.12 | **RC-27 (`close`)**, RC-28 |
| COM-005 | §5.2 `/purchases/receipts` | `purchase_receipts`, `purchase_receipt_lines`, `stock_moves` | 7.13 | RC-25 |
| COM-006/008 | §5.3 `/purchases/invoices` | `supplier_invoices`, `*_lines`, `*_taxes`, `*_installments` | §7.13 (párrafo "Factura de proveedor") | Sin wireframe propio; RC-22 |
| COM-011 | §6 `/treasury/payments` (`outbound`) | `payments`, `payment_allocations` | 7.17 | RC-14, RC-21 |
| INV-001 | §3 `/inventory/warehouses` | `warehouses` | Solo ruta (cajón) | Sin wireframe; RC-13 (Ventas) |
| INV-003/004 | (sin endpoint de escritura) | `stock_moves`, `stock_levels`, vistas `v_stock_integrity`… | — | — |
| INV-005 | §3 `/inventory/stock` | `stock_levels`, `stock_reservations`, `purchase_order_lines` (pendiente de recibir) | 7.14 | — |
| INV-006 | §3 `/inventory/products/{id}/kardex` | `stock_moves`, `product_costs` | 7.15 | — |
| INV-007 | §3 `/inventory/adjustments` | `inventory_adjustments`, `inventory_adjustment_lines` | 7.16 | — |
| INV-009 | (en `receive_stock`; `StockMoveOut.unit_cost`) | `product_costs`, `stock_moves.avg_cost_after` | 7.15 | RC-05 |
| INV-012 | Error `409 INSUFFICIENT_STOCK` | `warehouses.allow_negative_stock`, trigger | 5.12 | — |
| INF-001 | §7 `/dashboard` | (consultas sobre facturas, pedidos, stock) | 7.2 | RC-13 (permiso), RC-25 |
| INF-003 | §7 `/reports/sales` | (consulta sobre `sales_invoices`) | 7.21 | RC-32 |

Resumen de huecos:
- **Sin cobertura real**: aplicación de abonos (VEN-009), imagen de producto (MAE-004).
- **Cobertura inconsistente**: estados de pedido y de orden (VEN-004, COM-002), motivos de rechazo y cierre (VEN-001, COM-002), orden de creación de `payment_allocations` (VEN-015, COM-011).
- **Sin wireframe** (cubiertas por rutas y `MasterForm` genérico): categorías, unidades, impuestos, monedas, condiciones de pago, almacenes y factura de proveedor. No bloquea; el prototipo solo muestra shell, dashboard y editor de factura.
- **Sin criterios de aceptación** en ningún RF (RC-12).

### Estados de documento: esquema frente a API y diseño

| Documento | `schema.sql` | `03-api.md` | `07` §3.2 | Resultado |
|---|---|---|---|---|
| Presupuesto | draft, sent, accepted, rejected, cancelled | + `expired` calculado | 6 insignias | Coherente |
| Pedido de venta | draft, confirmed, **closed**, cancelled + `delivery_status`, `invoice_status` | sin `close` | muestra `closed` | RC-27 |
| Albarán | draft, validated, cancelled | igual | igual | Coherente |
| Factura de venta | draft, confirmed + `payment_status` pending, partial, paid | + `overdue` calculado | igual | Coherente |
| Orden de compra | draft, confirmed, received_partial, received, closed, cancelled | igual | igual | RC-27 (botón Cerrar) |
| Recepción | draft, validated, cancelled | igual | igual | Coherente |
| Factura de proveedor | draft, confirmed, cancelled + `payment_status` | igual | igual | Coherente |
| Ajuste de stock | draft, confirmed, cancelled | igual | igual | Coherente |
| Cobro/pago | posted, cancelled | igual | igual | Coherente |
| Ejercicio fiscal | open, closed | igual | — | Sin endpoint de cierre en F1 (el seed lo trae `closed`) |

## 4. Resueltas por sus autores (sin decisión pendiente)

| Origen | Tema | Estado |
|---|---|---|
| `06` #3, #4 | Tipos de dirección (`billing`/`delivery`) y métodos de pago alineados con `03` | Resuelta en el esquema |
| `06` #5 | UUIDv7: función `uuid_v7()` de respaldo | Resuelta |
| `06` #6 | `company_id` nulo solo en `audit_log` y `jobs` | Resuelta |
| `06` #7 | Unicidad de NIF con flag mantenido por trigger | Resuelta |
| `06` #8 | `version` solo en el documento, no en las líneas | Resuelta |
| `06` #9 | Unicidad `(series_id, fiscal_year_id, number_seq)` y `(series_id, number)` | Resuelta |
| `06` #10 | Formatos en `companies`, ajustes en `company_settings` | Resuelta |
| `06` #11 | Empresa activa con FK compuesta en `sessions` | Resuelta |
| `06` #13 | `last_document_date` en la secuencia | Resuelta |
| `07` I-01 | Referencia `docs/DISENO.md` | **Corregida** en `05` (ver §5) |
| `07` I-12 | Estados de presupuesto (6 insignias, `expired` calculado) | Sin acción |
| `07` I-15 | Sin PDF de orden de compra, recepción ni factura de proveedor en F1 | Sin acción (coherente con RF-COM-010 en F2) |

## 5. Cambios triviales aplicados

No se ha tocado `schema.sql`, `seed.sql` ni `checks.sql`.

| # | Archivo | Cambio |
|---|---|---|
| 1 | `05-plan-desarrollo.md` S0.1 | `docs/DISENO.md` → `docs/07-diseno-ui.md` (+ `design/tokens.css`, `design/prototipo.html`). |
| 2 | `05-plan-desarrollo.md` S0.1 | "wireframes de los 6 patrones" → "de los 8 patrones (arquitectura §10)". |
| 3 | `05-plan-desarrollo.md` S0.5 | `docs/esquema-core.md` → `docs/06-modelo-datos.md`, que ya contiene el modelo. |
| 4 | `05-plan-desarrollo.md` §6 punto 7 | "ADR-017 / PD-04" → "ADR-017 / PD-04 / RK-01..03" (PD-04 solo cubre los backups; la decisión incluye los riesgos de plataforma). |
| 5 | `01-requisitos.md` §8 | Quitadas las repeticiones "(y 003)" y "(y 002)", que ya estaban dentro de los rangos. |
| 6 | `07-diseno-ui.md` §13 | I-01 marcada como resuelta. |

## 5bis. Decisiones del usuario — 2026-12-08

**Restricción general (usuario): todo debe ser gratuito.** Toda herramienta, servicio o librería del proyecto tiene que tener coste cero (código abierto o plan gratuito). Cualquier propuesta futura que implique pago se descarta o se marca como plan B opcional.

Grupo A decidido (todas las opciones elegidas son gratuitas):

| ID | Decisión |
|---|---|
| RC-01 | Python + FastAPI. |
| RC-02 | Sesión en servidor con cookie HttpOnly, mismo origen. |
| RC-03 | `company_id` desde el inicio; RLS (función nativa de PostgreSQL) se decide al abrir S12. |
| RC-04 | Numeración sin saltos por serie y ejercicio; serie propia para rectificativas. |
| RC-05 | Coste medio ponderado por empresa. |
| RC-06 | Impuestos por documento; soporte de precios con IVA incluido; `tax_rounding` configurable. |
| RC-07 | Terceros unificados (`partners`). |
| RC-08 | Vercel Hobby + Render Free + Neon Free, solo demo/uso personal. Backups como artifacts de GitHub Actions. Plan B gratuito documentado (Oracle Cloud Always Free o local), sin montarlo. |
| RC-09 | `schema.sql` es la referencia; migraciones Alembic por sprint y test que compara `pg_dump --schema-only`. |
| RC-11 | 12 meses de auditoría en la BD con particiones mensuales (corregido de "anuales": con una partición por año no se pueden mantener exactamente 12 meses); lo anterior se exporta comprimido a almacenamiento gratuito (artifacts de GitHub o similar). |
| RC-13 | La matriz de `01` adopta el seed (puntos 1, 2, 3, 7); el seed añade `inventory.warehouse.view` a Ventas, `core.user.export` y aclara el permiso del dashboard (4, 5, 6). |
| RC-14 | Ventas registra cobros y Compras registra pagos; se actualiza la matriz de `01`. |
| RC-15 | SMTP con plan gratuito (Brevo o Resend) en producción, Mailpit en local, y enlace generado por el admin como respaldo. |
| RC-16 | Añadir `idle_expires_at` a `MeOut.session`. |
| RC-17 | CSP con `style-src 'self' 'unsafe-inline'` y `script-src 'self'`. |
| RC-18 | Añadir `@mantine/spotlight`, `@mantine/hooks`, `@tabler/icons-react` y `@fontsource-variable/inter` (todas de código abierto). |

Tareas, no decisiones (siguen pendientes de ejecutar): RC-10 (ejecutar el SQL; requiere Docker o PostgreSQL local), RC-12 (criterios de aceptación por módulo, a cargo de `documentador`), RC-19 (comprobar extensiones y límites al crear el proyecto en Neon).

### Aplicación de las decisiones (2026-12-08)

Trasladadas por `documentador` a `01`–`05` y `README.md`, y por `base-datos` a `06`, `schema.sql`, `seed.sql` y `checks.sql` (43 `OK:` esperados; sigue sin ejecutarse, RC-10). Ajuste técnico: `audit_log` usa particiones **mensuales** (las anuales no permiten 12 meses exactos); corregido en `01`, `02`, `04` y aquí.

Pendientes surgidos al aplicarlas:

| ID | Descripción | Propuesta |
|---|---|---|
| RC-40 | Los artifacts de GitHub Actions caducan (máx. ~90 días): no sirven para archivar la auditoría exportada. | Assets de GitHub Release en un repositorio privado (gratuito, sin caducidad), con copia local opcional. Verificar límites vigentes. |
| RC-41 | Empleado queda sin ningún permiso hasta F3 (se le retiró `reporting.dashboard.view` para cumplir la matriz). | Aceptable en el MVP; revisar al abrir RRHH. |
| RC-42 | `01` dice que Contabilidad y Admin conservan conciliar/anular cobros y pagos; el seed no lo concreta. | Verificarlo al escribir los criterios de aceptación de Tesorería. |
| RC-43 | Los IDs de las tareas de RC-12 (S1.12, S4.8, S6.7) van un sprint antes del módulo que documentan (intencionado: criterios antes de construir). | Ninguna acción. |
| RC-44 | Cualquier `DROP` de partición de auditoría es irreversible. | El job de exportación aborta si falla la verificación sha256 y el `DROP` requiere confirmación manual del usuario. |

## 6. Siguientes pasos

1. El usuario revisa la §2 (primero el grupo A) y responde con aprobar, cambiar o aplazar por ID.
2. `base-datos` ejecuta el SQL (RC-10) y aplica los cambios de RC-13, RC-21, RC-23, RC-28 y RC-39 en `schema.sql`/`seed.sql`.
3. Cada autor actualiza su documento con las decisiones: `01` (matriz, RC-13/14), `02` (RC-09, 17, 18), `03` (RC-16, 26, 27, 29), `05` (RC-12, 21).
4. Cuando el usuario apruebe, cada documento pasa a `APROBADO — <fecha>` (lo indica el usuario, no los agentes) y empieza S0.
