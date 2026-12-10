> Estado: BORRADOR — pendiente de revisión del usuario. **El SQL no se ha podido ejecutar en el entorno de diseño** (sin Docker ni `psql`; ver §13). Está escrito para PostgreSQL 17 y revisado a mano; hay que lanzarlo con `docker compose up` y `db/checks.sql` antes de darlo por bueno.

# ERP para PyME — Modelo de datos (MVP completo + fases 2-4)

Versión 0.1 · 2026-12-08 · Entradas: `01-requisitos.md`, `02-arquitectura.md` (§5, reglas R-01..R-14), `03-api.md`, `04-decisiones.md`.
Artefactos ejecutables: `db/schema.sql` (DDL del MVP), `db/seed.sql` (datos de demostración), `db/checks.sql` (comprobaciones), `db/docker-compose.yml`.

## 1. Resumen

- **64 tablas** en el MVP: 16 de núcleo, 15 de maestros, 8 de inventario, 13 de ventas, 10 de compras y 2 de tesorería mínima. Además 3 vistas de integridad, y 17 funciones en total (2 de negocio, `uuid_v7`, 10 de trigger y 4 de gestión de particiones de auditoría). `audit_log` es una tabla particionada (cuenta como 1 tabla; sus particiones mensuales no se cuentan).
- Esquema `public` único. Solo `audit_log` está particionada, por mes (RC-11, §10.1); el resto no lo necesita (se justifica en §10). Sin `ENUM` (R-11): estados `TEXT + CHECK`.
- Toda tabla de negocio lleva `company_id NOT NULL`, `UNIQUE (company_id, id)` y FKs compuestas `(company_id, x_id) → x(company_id, id)` (R-03). Se ha ido un paso más allá donde era barato: la propia BD garantiza que la dirección de un documento pertenece a su tercero, que un impuesto de venta no se usa en una compra, que una rectificativa es del mismo tercero que la factura original o que la empresa activa de una sesión es una de la que el usuario es miembro.
- La lógica que **no** puede ser una restricción (cálculo de impuestos, transiciones de estado, reservas, `Σ allocations = amount`) queda en el servicio y se indica explícitamente en §3.

### 1.1 Cómo leer las tablas

- `Null`: "no" = `NOT NULL`; "no\*" en la fila de columnas comunes indica que `created_by`/`updated_by` son nullables (el resto no).
- "Columnas comunes R-07" = `created_at, created_by, updated_at, updated_by, version`. Las trae toda entidad editable. No las traen: las líneas de documento (solo `created_at/updated_at`: la API reemplaza el conjunto de líneas y el `version` es del documento), las tablas append-only y las tablas de infraestructura.
- Todas las FKs son `ON DELETE RESTRICT` salvo las de hijos "propiedad" del padre (líneas, impuestos, vencimientos, direcciones, contactos), que son `CASCADE`: solo se pueden borrar con el padre, y los triggers de inmutabilidad impiden borrar el padre si ya no es borrador (R-08).
- Los nombres de columna de monedas, cantidades y porcentajes siguen R-04: importes `NUMERIC(19,4)`, precios/costes/tipos de cambio `NUMERIC(19,6)`, cantidades `NUMERIC(18,6)`, porcentajes `NUMERIC(9,4)`.

## 2. Diagramas ER por módulo

Se muestran claves y columnas relevantes. En el ER, `company_id` está en todas las tablas salvo las globales y no se dibuja (se omite también en las FKs compuestas para no saturar).

### 2.1 Núcleo

```mermaid
erDiagram
  companies ||--|| company_settings : "1:1"
  companies ||--o{ roles : tiene
  companies ||--o{ user_company_memberships : tiene
  companies ||--o{ fiscal_years : tiene
  companies ||--o{ document_series : tiene
  users ||--o{ user_company_memberships : "pertenece (global)"
  users ||--o{ sessions : abre
  users ||--o{ password_reset_tokens : solicita
  user_company_memberships ||--o{ membership_roles : asigna
  roles ||--o{ membership_roles : "se asigna"
  roles ||--o{ role_permissions : concede
  permissions ||--o{ role_permissions : "catálogo global"
  user_company_memberships ||--o{ sessions : "empresa activa (company_id,user_id)"
  document_series ||--o{ document_sequences : "por ejercicio"
  fiscal_years ||--o{ document_sequences : "por serie"
  companies ||--o{ audit_log : registra
  companies ||--o{ domain_events : emite
  companies ||--o{ jobs : encola
  currencies ||--o{ companies : "moneda base"

  companies { uuid id PK
    text legal_name
    text tax_id UK
    char3 base_currency_code FK
    text timezone
    bytea logo }
  users { uuid id PK
    text email UK
    text password_hash
    int failed_login_count
    timestamptz locked_until }
  sessions { uuid id PK
    bytea token_hash UK
    uuid user_id FK
    uuid active_company_id FK
    timestamptz expires_at }
  document_sequences { uuid series_id PK
    uuid fiscal_year_id PK
    bigint next_number
    date last_document_date }
  audit_log { uuid id PK "PK compuesta (id, occurred_at); particionada por mes"
    timestamptz occurred_at PK
    uuid company_id
    uuid user_id
    text entity_type
    uuid entity_id
    text action
    jsonb changes }
  domain_events { uuid id PK
    text event_type
    uuid aggregate_id
    jsonb payload
    text accounting_status }
```

### 2.2 Maestros

```mermaid
erDiagram
  partners ||--o{ partner_addresses : tiene
  partners ||--o{ partner_contacts : tiene
  partners ||--o{ partner_bank_accounts : tiene
  payment_terms ||--o{ payment_term_lines : detalla
  payment_terms ||--o{ partners : "cond. cliente/proveedor"
  payment_methods ||--o{ partners : "método cliente/proveedor"
  product_categories ||--o{ product_categories : "parent_id"
  product_categories ||--o{ products : clasifica
  uom_categories ||--o{ uoms : agrupa
  uoms ||--o{ products : "unidad base/compra"
  products ||--o{ product_taxes : "impuestos"
  taxes ||--o{ product_taxes : "(id, scope)"
  company_currencies ||--o{ exchange_rates : "tipos de cambio"

  partners { uuid id PK
    text code UK
    text name
    text tax_id
    text tax_id_norm
    bool enforce_tax_id_unique
    bool is_customer
    bool is_supplier
    numeric credit_limit }
  products { uuid id PK
    text sku UK
    text type
    uuid category_id FK
    uuid uom_id FK
    numeric sale_price
    numeric standard_cost
    text barcode UK }
  taxes { uuid id PK
    text name
    numeric rate
    text scope
    date valid_from
    date valid_to }
  uoms { uuid id PK
    text code UK
    numeric ratio
    bool is_reference }
```

### 2.3 Inventario

```mermaid
erDiagram
  warehouses ||--o{ stock_levels : "saldo"
  products ||--o{ stock_levels : "saldo"
  products ||--|| product_costs : "coste medio (empresa)"
  warehouses ||--o{ stock_moves : en
  products ||--o{ stock_moves : de
  stock_moves ||--o| stock_moves : "reversed_move_id"
  inventory_adjustments ||--o{ inventory_adjustment_lines : tiene
  warehouses ||--o{ inventory_adjustments : en
  sales_order_lines ||--o{ stock_reservations : reserva
  inventory_adjustments ..> stock_moves : "source (polimórfico)"
  sales_deliveries ..> stock_moves : "source (polimórfico)"
  purchase_receipts ..> stock_moves : "source (polimórfico)"

  stock_moves { uuid id PK
    bigint seq UK
    text move_type
    smallint direction "generada"
    numeric quantity "siempre > 0"
    numeric unit_cost
    numeric total_value
    numeric avg_cost_after
    date move_date
    text source_type
    uuid source_id
    uuid reversed_move_id FK }
  stock_levels { uuid product_id PK
    uuid warehouse_id PK
    numeric qty_on_hand
    numeric qty_reserved }
  product_costs { uuid product_id PK
    numeric avg_cost
    numeric qty_total }
  stock_reservations { uuid id PK
    uuid order_line_id FK
    numeric quantity
    text status }
```

### 2.4 Ventas

```mermaid
erDiagram
  partners ||--o{ sales_quotes : cliente
  sales_quotes ||--o{ sales_quote_lines : tiene
  sales_quote_lines ||--o{ sales_quote_line_taxes : impuestos
  sales_quotes ||--o| sales_orders : "quote_id"
  sales_orders ||--o{ sales_order_lines : tiene
  sales_quote_lines ||--o{ sales_order_lines : "quote_line_id"
  sales_order_lines ||--o{ sales_order_line_taxes : impuestos
  sales_orders ||--o{ sales_deliveries : "entregas parciales"
  sales_deliveries ||--o{ sales_delivery_lines : tiene
  sales_order_lines ||--o{ sales_delivery_lines : "order_line_id"
  sales_invoices ||--o{ sales_invoice_lines : tiene
  sales_order_lines ||--o{ sales_invoice_lines : "order_line_id"
  sales_delivery_lines ||--o{ sales_invoice_lines : "delivery_line_id"
  sales_invoice_lines ||--o{ sales_invoice_line_taxes : impuestos
  sales_invoices ||--o{ sales_invoice_taxes : "desglose"
  sales_invoices ||--o{ sales_invoice_installments : vencimientos
  sales_invoices ||--o{ sales_invoices : "rectified_invoice_id"
  sales_invoice_lines ||--o{ sales_invoice_lines : "rectified_line_id"

  sales_invoices { uuid id PK
    text invoice_type "invoice|credit_note"
    text number "NULL en borrador"
    bigint number_seq
    text status "draft|confirmed"
    text payment_status
    numeric amount_net
    numeric amount_tax
    numeric amount_total
    numeric amount_residual
    jsonb partner_snapshot
    uuid rectified_invoice_id FK }
  sales_order_lines { uuid id PK
    numeric quantity
    numeric qty_delivered "<= quantity"
    numeric qty_invoiced "<= quantity" }
  sales_invoice_installments { uuid id PK
    date due_date
    numeric amount
    numeric amount_residual }
```

### 2.5 Compras

```mermaid
erDiagram
  partners ||--o{ purchase_orders : proveedor
  purchase_orders ||--o{ purchase_order_lines : tiene
  purchase_order_lines ||--o{ purchase_order_line_taxes : impuestos
  purchase_orders ||--o{ purchase_receipts : "recepciones parciales"
  purchase_receipts ||--o{ purchase_receipt_lines : tiene
  purchase_order_lines ||--o{ purchase_receipt_lines : "order_line_id"
  supplier_invoices ||--o{ supplier_invoice_lines : tiene
  purchase_order_lines ||--o{ supplier_invoice_lines : "order_line_id"
  purchase_receipt_lines ||--o{ supplier_invoice_lines : "receipt_line_id"
  supplier_invoice_lines ||--o{ supplier_invoice_line_taxes : impuestos
  supplier_invoices ||--o{ supplier_invoice_taxes : desglose
  supplier_invoices ||--o{ supplier_invoice_installments : vencimientos
  partners ||--o{ supplier_invoices : proveedor

  supplier_invoices { uuid id PK
    text number "interno, al confirmar (NULL en borrador)"
    text supplier_invoice_number "UK parcial si confirmada"
    text status "draft|confirmed|cancelled"
    text payment_status
    numeric amount_total
    numeric amount_residual }
  purchase_receipt_lines { uuid id PK
    numeric quantity_base
    numeric unit_cost "moneda base" }
```

### 2.6 Tesorería mínima

```mermaid
erDiagram
  partners ||--o{ payments : "cobra/paga"
  payment_methods ||--o{ payments : método
  payments ||--o{ payment_allocations : asigna
  sales_invoices ||--o{ payment_allocations : "inbound"
  supplier_invoices ||--o{ payment_allocations : "outbound"

  payments { uuid id PK
    text number
    text direction "inbound|outbound"
    uuid partner_id FK
    date payment_date
    numeric amount
    text status "posted|cancelled"
    uuid bank_account_id "F2, sin FK" }
  payment_allocations { uuid id PK
    uuid payment_id FK
    text direction
    uuid partner_id
    uuid sales_invoice_id FK "XOR"
    uuid supplier_invoice_id FK "XOR"
    numeric amount }
```

## 3. Cómo se garantiza cada regla (R-01..R-14)

Leyenda del mecanismo: **C** = constraint declarativo (PK/FK/UNIQUE/CHECK/EXCLUDE/índice), **T** = trigger o función en la BD, **G** = privilegio (`GRANT/REVOKE`), **S** = transacción/servicio de la aplicación.

| Regla | Qué se exige | Cómo queda garantizada | Mec. |
|---|---|---|---|
| R-01 UUIDv7 | PKs `uuid`, generadas por el backend | `id uuid PRIMARY KEY DEFAULT uuid_v7()`. PostgreSQL 17 no trae `uuidv7()` (llega en 18), así que `schema.sql` define `uuid_v7()` (48 bits de milisegundos + versión 7) como valor por defecto de respaldo. El backend genera el UUID y lo envía. Los números de documento son aparte (`number`). | C, S |
| R-02 `company_id` | Todas las tablas de negocio, `NOT NULL` | `company_id uuid NOT NULL REFERENCES companies(id)` en toda tabla de negocio. Globales: `users`, `sessions`, `password_reset_tokens`, `currencies`, `permissions`. `audit_log` y `jobs` tienen `company_id` **nullable** (eventos previos a elegir empresa: login, jobs de sistema). | C |
| R-03 FKs compuestas | Sin referencias entre empresas | Cada tabla con empresa declara `UNIQUE (company_id, id)` y toda FK a otra tabla con empresa es `(company_id, x_id) → x(company_id, id)`. `checks.sql` §6.3 lo prueba (FK cruzada → `foreign_key_violation`). Excepciones deliberadas: `audit_log` (sin FKs a entidades, debe sobrevivir) y `stock_moves.source_*` (origen polimórfico). | C |
| R-04 Dinero | `NUMERIC` con escalas fijas | Importes `numeric(19,4)`, precios/costes/tipos `numeric(19,6)`, cantidades `numeric(18,6)`, porcentajes `numeric(9,4)`. Ningún `float/real/money`. CHECKs de signo (`quantity > 0`, `unit_price >= 0`, `amount_total = amount_net + amount_tax`). | C |
| R-05 Moneda | `currency_code` y `exchange_rate` por documento | Columnas `currency_code char(3) NOT NULL REFERENCES currencies`, `exchange_rate numeric(19,6) NOT NULL DEFAULT 1 CHECK (> 0)` en todo documento. F1 solo usa la base (lo impone el servicio: `422 CURRENCY_NOT_SUPPORTED`). Cifras en moneda base se guardan donde hacen falta: `stock_moves.unit_cost/total_value`, `purchase_receipt_lines.unit_cost` y el payload de `domain_events`. | C, S |
| R-06 Fechas | `DATE` para negocio, `timestamptz` para instantes | Fechas de documento, vencimiento y movimiento: `date`. `created_at`, `confirmed_at`, `occurred_at`, `expires_at`: `timestamptz`. Nunca `timestamp` sin zona. | C |
| R-07 Columnas comunes | `created_*`, `updated_*`, `version` | Presentes en toda entidad editable. `updated_at` lo mantiene el trigger `fn_touch_updated_at` (solo si la fila cambia); `version` lo incrementa SQLAlchemy (`version_id_col`), el trigger **no** lo toca para no duplicar el incremento. `CHECK (version >= 1)`. | C, T, S |
| R-08 Sin borrado | Maestros con documentos no se borran | Todas las FKs a maestros son `ON DELETE RESTRICT` y los maestros tienen `is_active`. El trigger `fn_no_delete_numbered` impide borrar cualquier documento numerado (`quotes, orders, deliveries, receipts, supplier_invoices, adjustments, payments`); las facturas de venta en borrador (sin número) sí se pueden borrar, las confirmadas no (R-09). `CASCADE` solo en hijos propios (líneas, impuestos, vencimientos, direcciones, contactos). | C, T |
| R-09 Inmutabilidad | `stock_moves`, `audit_log`, `domain_events`, facturas confirmadas | (a) `stock_moves` y `audit_log`: triggers `BEFORE UPDATE OR DELETE` por fila y `BEFORE TRUNCATE` que lanzan `ERP10`; y `REVOKE UPDATE, DELETE, TRUNCATE` al rol de la aplicación. En `audit_log` (particionada) hay que repetirlo en **cada partición**: los triggers de fila del padre se clonan solos a las particiones, pero los de sentencia (`TRUNCATE`) no, y los privilegios por defecto dan a `erp_app` todo sobre tablas nuevas; `fn_audit_harden_partition()` añade el trigger `TRUNCATE` y revoca privilegios en cada partición creada. `DETACH`/`DROP` de una partición no están bloqueados por triggers: los impide solo la falta de propiedad (`erp_app` no es dueño) y se reservan a `erp_owner` (§10.1). (b) `domain_events`: trigger que compara el JSON de la fila sin las columnas `accounting_status/processed_at/error_message`; `GRANT UPDATE` solo sobre esas tres columnas. (c) Facturas de venta/proveedor: `fn_invoice_header_guard` (confirmada ⇒ solo `amount_residual`, `payment_status`, `version`, `updated_*`; en proveedor además la transición `confirmed → cancelled`) y `fn_child_guard` sobre líneas, impuestos por línea, desglose y vencimientos (estos últimos solo permiten `amount_residual`). (d) El rol `erp_app` no es propietario de nada, no tiene `TRUNCATE` ni DDL; `checks.sql` §6.14 lo comprueba. | T, G |
| R-10 Instantáneas | Datos del tercero e impuestos en el documento emitido | `partner_snapshot jsonb` (nombre, NIF, dirección fiscal), obligatorio por CHECK al confirmar facturas (`status <> 'draft'`). `*_line_taxes` y `*_invoice_taxes` guardan `tax_name` y `tax_rate` copiados; `tax_id` sigue apuntando al maestro por trazabilidad y `taxes` impide cambiar la tasa de un impuesto usado (se crea otro con otra vigencia). Las descripciones de línea (`description`) también son copia. | C, S |
| R-11 Estados | `TEXT + CHECK` | Todos los estados son `text` con `CHECK (status IN (...))`. Las transiciones válidas las controla el servicio; la BD solo añade las coherencias que se pueden expresar (p. ej. `(status='validated') = (validated_at IS NOT NULL)`, `(status='draft') = (number IS NULL)` en facturas). | C, S |
| R-12 Índices | `(company_id, búsqueda)`, único `(company_id, number)`, trigram | Cada listado tiene `(company_id, fecha DESC, id DESC)` y, según filtros, `(company_id, partner_id, fecha)` y `(company_id, status, fecha)`. Trigram (`pg_trgm`, `gin_trgm_ops`) en `partners(name, code)`, `products(name, sku)` y `sales_invoices(number)`. Único por número: `UNIQUE (company_id, series_id, number)`. | C |
| R-13 Unicidades | código, SKU, barras, almacén, factura de proveedor, serie/ejercicio/número | `partners (company_id, code)`; `products (company_id, sku)` y `(company_id, barcode)` parcial; `warehouses (company_id, code)`; `ux_supplier_invoices_number` = `(company_id, partner_id, lower(btrim(supplier_invoice_number))) WHERE status='confirmed'`; `UNIQUE (company_id, series_id, fiscal_year_id, number_seq)` en todo documento numerado; `UNIQUE (company_id, series_id, number)`. | C |
| R-14 NIF único | `warn` o `block` por empresa | Con `warn` solo el servicio avisa (`warnings[]`). Con `block` lo garantiza la BD: un índice único no puede leer `company_settings`, así que el trigger `fn_partner_tax_flag` normaliza el NIF a `tax_id_norm` (mayúsculas, sin separadores) y copia `enforce_tax_id_unique = (tax_id_uniqueness = 'block')`; el índice único parcial `ux_partners_tax_id_block (company_id, tax_id_norm) WHERE enforce_tax_id_unique` hace el resto, sin carreras entre altas simultáneas. Al cambiar el ajuste a `block`, `fn_settings_tax_mode` reevalúa los terceros y el `UPDATE` falla si ya hay duplicados. | C, T, S |

### 3.1 Decisiones transversales (ADR) y cómo se materializan

| Decisión | Mecanismo en la BD |
|---|---|
| ADR-010 numeración sin saltos | `document_sequences` + `fn_next_document_number()`: `INSERT ... ON CONFLICT DO NOTHING` de la fila y `SELECT ... FOR UPDATE` sobre ella; incrementa `next_number` en la transacción del llamante (si hace rollback no se consume). `last_document_date` + parámetro `p_enforce_date_order` ⇒ `DATE_BEFORE_LAST_INVOICE` (`ERP22`). Sin ejercicio abierto ⇒ `ERP21`. Duplicados imposibles por `UNIQUE (series_id, fiscal_year_id, number_seq)`. Las facturas de venta y de proveedor nacen con `number = NULL` y se numeran al confirmar (CHECK `(status='draft') = (number is null)`, así el borrador se puede borrar sin huecos; fase B); el resto, al crear. |
| ADR-011 stock | `stock_moves` inmutable + `stock_levels` y `product_costs` materializados, mantenidos por `fn_record_stock_move()` (implementación de referencia que el backend replica con SQLAlchemy o invoca): bloquea `product_costs` y `stock_levels` con `FOR UPDATE`, calcula el coste medio, inserta el movimiento y actualiza saldos. El trigger `fn_check_stock_level` rechaza saldo negativo salvo `warehouses.allow_negative_stock` (`ERP03`). Las vistas `v_stock_integrity`, `v_cost_integrity` y `v_reservation_integrity` deben devolver 0 filas (`GET /inventory/integrity-check`). |
| ADR-012 dinero/impuestos | Redondeo y cálculo en `shared/money.py`; la BD guarda el resultado y verifica `amount_total = amount_net + amount_tax`. `line_net` es el bruto de línea (con impuestos incluidos si `prices_include_tax`). El desglose por impuesto se guarda en `*_invoice_taxes`. |
| ADR-013 eventos | `domain_events` con `payload jsonb` autosuficiente (`schema_version`), escrito en la transacción del documento. Índice parcial sobre `pending/error` para el backfill de F2. |
| ADR-014 versión | Columna `version` + `UPDATE ... WHERE version = :v` del ORM. |
| ADR-015 jobs | Tabla `jobs` con índice parcial para `FOR UPDATE SKIP LOCKED`. |

## 4. Referencia de tablas del MVP

En cada tabla: columnas con tipo, nulabilidad y default; después restricciones de tabla (UNIQUE, FK compuestas, CHECK multicolumna) e índices. La justificación de lo no obvio va en el párrafo previo a cada tabla. (Esta sección se ha generado a partir de `db/schema.sql`, que es la fuente de verdad.)

### Tablas de Núcleo (core)

#### `currencies`

Catálogo ISO global (R-02). Clave natural `code`: es estable y evita un JOIN para mostrar la moneda.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `code` | char(3) | no |  | PK; CHECK code ~ '^[A-Z]{3}$' |
| `name` | text | no |  |  |
| `symbol` | text | no |  |  |
| `decimals` | smallint | no | `2` | CHECK decimals between 0 and 6 |

#### `users`

Global (R-02): un usuario puede pertenecer a varias empresas. `email` es único (índice sobre el valor ya en minúsculas, forzado por CHECK, sin extensión `citext`). Solo guarda el hash (Argon2id lo calcula el backend).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `email` | text | no |  | CHECK email = lower(email) and position('@' in email) > 1 |
| `name` | text | no |  | CHECK length(btrim(name)) > 0 |
| `password_hash` | text | no |  |  |
| `is_active` | boolean | no | `true` |  |
| `failed_login_count` | integer | no | `0` | CHECK failed_login_count >= 0 |
| `locked_until` | timestamptz | sí |  |  |
| `last_login_at` | timestamptz | sí |  |  |
| `locale` | text | no | `'es-ES'` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Índices:
- `ux_users_email` (único) (email)

#### `companies`

Raíz del multi-tenant. El logo (≤ 512 KB, CHECK) vive en `bytea` porque Render no tiene disco persistente; si el volumen de Neon aprieta, se mueve al almacén de objetos de F2.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `legal_name` | text | no |  | CHECK length(btrim(legal_name)) > 0 |
| `trade_name` | text | sí |  |  |
| `tax_id` | text | no |  |  |
| `street` | text | sí |  |  |
| `street2` | text | sí |  |  |
| `city` | text | sí |  |  |
| `postal_code` | text | sí |  |  |
| `province` | text | sí |  |  |
| `country_code` | char(2) | sí |  | CHECK country_code ~ '^[A-Z]{2}$' |
| `email` | text | sí |  |  |
| `phone` | text | sí |  |  |
| `base_currency_code` | char(3) | no |  | FK → currencies(code) |
| `fiscal_year_start_month` | smallint | no | `1` | CHECK fiscal_year_start_month between 1 and 12 |
| `timezone` | text | no | `'Europe/Madrid'` |  |
| `locale` | text | no | `'es-ES'` |  |
| `date_format` | text | no | `'DD/MM/YYYY'` |  |
| `logo` | bytea | sí |  | CHECK octet_length(logo) <= 524288 |
| `logo_mime` | text | sí |  | CHECK logo_mime in ('image/png', 'image/jpeg', 'image/svg+xml') |
| `is_active` | boolean | no | `true` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `check ((logo is null) = (logo_mime is null))`

Índices:
- `ux_companies_tax_id` (único) (tax_id)

#### `permissions`

Catálogo global sembrado desde el código. El CHECK obliga a que `code = módulo.recurso.acción`, así nadie siembra un permiso mal formado.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `code` | text | no |  | PK; CHECK code ~ '^[a-z_]+\.[a-z_]+\.[a-z_]+$' |
| `module` | text | no |  |  |
| `resource` | text | no |  |  |
| `action` | text | no |  |  |
| `label_key` | text | no |  |  |

Restricciones de tabla:
- `check (code = module || '.' || resource || '.' || action)`

#### `roles`

Por empresa (ADR-008). `UNIQUE (company_id, id)` es el destino de las FKs compuestas (R-03).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `name` | text | no |  | CHECK length(btrim(name)) > 0 |
| `description` | text | sí |  |  |
| `is_system` | boolean | no | `false` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, name)`

#### `role_permissions`

PK `(role_id, permission_code)`; `company_id` redundante solo para la FK compuesta hacia `roles`.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `role_id` | uuid | no |  |  |
| `permission_code` | text | no |  | FK → permissions(code) on delete restrict |

Restricciones de tabla:
- `primary key (role_id, permission_code)`
- `foreign key (company_id, role_id) references roles (company_id, id) on delete cascade`

Índices:
- `ix_role_permissions_company` (company_id, role_id)

#### `user_company_memberships`

`UNIQUE (company_id, user_id)` sirve de destino a la FK de `sessions`: la empresa activa de una sesión solo puede ser una de la que el usuario es miembro. El índice parcial garantiza una única empresa por defecto por usuario.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `user_id` | uuid | no |  | FK → users(id) on delete restrict |
| `is_default` | boolean | no | `false` |  |
| `is_active` | boolean | no | `true` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, user_id)`

Índices:
- `ux_memberships_one_default` (único) (user_id) where is_default

#### `membership_roles`

Las FKs compuestas impiden asignar un rol de otra empresa (`422 ROLE_NOT_IN_COMPANY` lo garantiza la BD).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `membership_id` | uuid | no |  |  |
| `role_id` | uuid | no |  |  |

Restricciones de tabla:
- `primary key (membership_id, role_id)`
- `foreign key (company_id, membership_id) references user_company_memberships (company_id, id) on delete cascade`
- `foreign key (company_id, role_id) references roles (company_id, id) on delete restrict`

Índices:
- `ix_membership_roles_role` (company_id, role_id)

#### `sessions`

Global (R-02). Solo se guarda el SHA-256 del token (32 bytes). La FK `(active_company_id, user_id)` es la pieza de aislamiento de la capa 1 (§7.3). Sin `version` ni auditoría: es dato de infraestructura.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `token_hash` | bytea | no |  | CHECK octet_length(token_hash) = 32 |
| `user_id` | uuid | no |  | FK → users(id) on delete cascade |
| `active_company_id` | uuid | sí |  |  |
| `created_at` | timestamptz | no | `now()` |  |
| `last_seen_at` | timestamptz | no | `now()` |  |
| `expires_at` | timestamptz | no |  |  |
| `absolute_expires_at` | timestamptz | no |  |  |
| `revoked_at` | timestamptz | sí |  |  |
| `ip` | inet | sí |  |  |
| `user_agent` | text | sí |  |  |

Restricciones de tabla:
- `foreign key (active_company_id, user_id) references user_company_memberships (company_id, user_id) on delete restrict`
- `check (expires_at <= absolute_expires_at)`

Índices:
- `ux_sessions_token` (único) (token_hash)
- `ix_sessions_user` (user_id)
- `ix_sessions_expires` (absolute_expires_at)

**Caducidad (RC-16)**: no hace falta columna nueva. `expires_at` es la caducidad **por inactividad** (deslizante: `last_seen_at + company_settings.session_idle_minutes`, nunca mayor que `absolute_expires_at`) y es lo que la API expone como `MeOut.session.idle_expires_at`; `absolute_expires_at` es el tope duro de 12 h y se expone como `expires_at`. El servidor renueva `expires_at` y `last_seen_at` en cada petición (con un umbral para no escribir en cada una).

#### `password_reset_tokens`

Hash del token, un solo uso (`used_at`) y caducidad de 1 h.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `token_hash` | bytea | no |  | CHECK octet_length(token_hash) = 32 |
| `user_id` | uuid | no |  | FK → users(id) on delete cascade |
| `created_at` | timestamptz | no | `now()` |  |
| `expires_at` | timestamptz | no |  |  |
| `used_at` | timestamptz | sí |  |  |

Índices:
- `ux_pwreset_token` (único) (token_hash)
- `ix_pwreset_user` (user_id)

#### `fiscal_years`

`EXCLUDE USING gist` con `daterange` impide ejercicios solapados dentro de la empresa (`409 OVERLAPPING_FISCAL_YEAR`) sin depender de la aplicación. Requiere `btree_gist`.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `code` | text | no |  |  |
| `start_date` | date | no |  |  |
| `end_date` | date | no |  |  |
| `status` | text | no | `'open'` | CHECK status in ('open', 'closed') |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, code)`
- `check (end_date > start_date)`
- `exclude using gist (company_id with =, daterange(start_date, end_date, '[]') with &&)`

#### `document_series`

Una serie por tipo de documento; el índice parcial `ux_document_series_default` garantiza una única serie por defecto por tipo. El CHECK de `document_type` es una lista cerrada (se amplía con migración al añadir tipos de F2+).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `document_type` | text | no |  | CHECK document_type in ( 'sales_quote', 'sales_order', 'sales_delivery', 'sales_invoice', 'sales_credit_note', 'purchase_order', 'purchase_receipt', 'supplier_invoice', 'inventory_adjustment', 'payment_in', 'payment_out') |
| `code` | text | no |  |  |
| `prefix` | text | no |  | CHECK prefix ~ '^[A-Z0-9]{1,10}$' |
| `padding` | smallint | no | `4` | CHECK padding between 3 and 8 |
| `is_default` | boolean | no | `false` |  |
| `is_active` | boolean | no | `true` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, document_type, code)`

Índices:
- `ux_document_series_default` (único) (company_id, document_type) where is_default

#### `document_sequences`

Fila que se bloquea con `SELECT ... FOR UPDATE` (ADR-010). `last_document_date` guarda la última fecha numerada para `DATE_BEFORE_LAST_INVOICE` bajo el mismo bloqueo. PK `(series_id, fiscal_year_id)`.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `series_id` | uuid | no |  |  |
| `fiscal_year_id` | uuid | no |  |  |
| `next_number` | bigint | no | `1` | CHECK next_number >= 1 |
| `last_document_date` | date | sí |  |  |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `primary key (series_id, fiscal_year_id)`
- `foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict`
- `foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict`

Índices:
- `ix_document_sequences_fy` (company_id, fiscal_year_id)

#### `audit_log`

Append-only (trigger + privilegios). `company_id` es nullable solo para eventos previos a elegir empresa (login). Sin FKs a las entidades auditadas: el log debe sobrevivir a cualquier cambio. **Particionada por rango mensual** de `occurred_at` (límites en UTC, RC-11): retención de 12 meses en la BD y exportación del resto (§10.1). La PK es `(id, occurred_at)` porque la PK de una tabla particionada debe incluir la clave de partición; el `id` sigue siendo único en la práctica (UUIDv7) pero la BD no lo garantiza entre particiones, y nadie referencia `audit_log` por FK. Particiones `audit_log_YYYY_MM` más `audit_log_default` (recoge filas fuera de rango; debe estar siempre vacía).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | sí |  | FK → companies(id) on delete restrict |
| `user_id` | uuid | sí |  | FK → users(id) on delete restrict |
| `occurred_at` | timestamptz | no | `now()` |  |
| `entity_type` | text | no |  |  |
| `entity_id` | uuid | sí |  |  |
| `parent_entity_type` | text | sí |  |  |
| `parent_entity_id` | uuid | sí |  |  |
| `action` | text | no |  | CHECK action ~ '^[a-z_]+$' |
| `changes` | jsonb | sí |  |  |
| `request_id` | text | sí |  |  |
| `ip` | inet | sí |  |  |

Restricciones de tabla:
- `check ((parent_entity_type is null) = (parent_entity_id is null))`

Índices:
- `ix_audit_company_time` (company_id, occurred_at desc)
- `ix_audit_entity` (company_id, entity_type, entity_id, occurred_at desc)
- `ix_audit_parent` (company_id, parent_entity_id, occurred_at desc) where parent_entity_id is not null
- `ix_audit_user` (company_id, user_id, occurred_at desc)

Los cuatro índices se declaran en el padre y PostgreSQL los crea en cada partición. Las consultas de la pantalla de auditoría siempre llevan `occurred_at` (rango por defecto: últimos 30 días), de modo que el planificador poda particiones.

#### `domain_events`

Append-only salvo `accounting_status`, `processed_at` y `error_message` (trigger y `GRANT UPDATE` por columnas). El índice parcial solo contiene los pendientes/erróneos: es lo que lee el backfill de F2.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `event_type` | text | no |  |  |
| `aggregate_type` | text | no |  |  |
| `aggregate_id` | uuid | no |  |  |
| `occurred_at` | timestamptz | no | `now()` |  |
| `payload` | jsonb | no |  |  |
| `schema_version` | integer | no | `1` | CHECK schema_version >= 1 |
| `accounting_status` | text | no | `'pending'` | CHECK accounting_status in ('pending', 'posted', 'skipped', 'error') |
| `processed_at` | timestamptz | sí |  |  |
| `error_message` | text | sí |  |  |

Restricciones de tabla:
- `check ((accounting_status in ('posted', 'skipped')) = (processed_at is not null) or accounting_status = 'error')`

Índices:
- `ix_domain_events_pending` (company_id, occurred_at) where accounting_status in ('pending', 'error')
- `ix_domain_events_aggregate` (company_id, aggregate_type, aggregate_id)

#### `jobs`

Cola ADR-015. El índice parcial `ix_jobs_queue` sirve a `WHERE status='queued' AND run_after <= now() ORDER BY run_after FOR UPDATE SKIP LOCKED`.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | sí |  | FK → companies(id) on delete restrict |
| `job_type` | text | no |  |  |
| `payload` | jsonb | no | `'{}'::jsonb` |  |
| `status` | text | no | `'queued'` | CHECK status in ('queued', 'running', 'done', 'failed') |
| `attempts` | integer | no | `0` | CHECK attempts >= 0 |
| `max_attempts` | integer | no | `3` | CHECK max_attempts >= 1 |
| `run_after` | timestamptz | no | `now()` |  |
| `locked_at` | timestamptz | sí |  |  |
| `locked_by` | text | sí |  |  |
| `last_error` | text | sí |  |  |
| `created_at` | timestamptz | no | `now()` |  |
| `finished_at` | timestamptz | sí |  |  |

Índices:
- `ix_jobs_queue` (run_after) where status = 'queued'

### Tablas de Maestros (masterdata)

#### `uom_categories`

Por empresa (las conversiones solo se permiten dentro de una categoría).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `name` | text | no |  |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, name)`

#### `uoms`

`ratio` = unidades de referencia que contiene. Un índice único parcial garantiza una única unidad de referencia (ratio 1) por categoría.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `category_id` | uuid | no |  |  |
| `code` | text | no |  |  |
| `name` | text | no |  |  |
| `ratio` | numeric(19,6) | no |  | CHECK ratio > 0 |
| `rounding` | numeric(18,6) | no | `0.01` | CHECK rounding > 0 |
| `is_reference` | boolean | no | `false` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, code)`
- `foreign key (company_id, category_id) references uom_categories (company_id, id) on delete restrict`
- `check (not is_reference or ratio = 1)`

Índices:
- `ux_uoms_one_reference` (único) (category_id) where is_reference
- `ix_uoms_category` (company_id, category_id)

#### `taxes`

`rate` admite negativos (retenciones). `UNIQUE (company_id, id, scope)` es el destino de las FKs que garantizan que un documento de venta solo use impuestos `sale` y uno de compra solo `purchase` (`422 TAX_SCOPE_MISMATCH`). Un impuesto usado no cambia de tasa: se crea otro con otra vigencia (`UNIQUE ... valid_from`).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `name` | text | no |  |  |
| `rate` | numeric(9,4) | no |  | CHECK rate between -100 and 100 |
| `scope` | text | no |  | CHECK scope in ('sale', 'purchase') |
| `ledger_account_code` | text | sí |  |  |
| `valid_from` | date | no | `date '2000-01-01'` |  |
| `valid_to` | date | sí |  |  |
| `is_active` | boolean | no | `true` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, id, scope)`
- `unique (company_id, scope, name, valid_from)`
- `check (valid_to is null or valid_to >= valid_from)`

#### `company_currencies`

Monedas activadas por empresa. F1 solo usa la base, pero el esquema ya guarda moneda y cambio en los documentos (ADR-021.5).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `currency_code` | char(3) | no |  | FK → currencies(code) |
| `is_enabled` | boolean | no | `true` |  |

Restricciones de tabla:
- `primary key (company_id, currency_code)`

#### `exchange_rates`

Unidades de moneda base por 1 unidad de la moneda. Único por empresa/moneda/fecha.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `currency_code` | char(3) | no |  | FK → currencies(code) |
| `rate_date` | date | no |  |  |
| `rate` | numeric(19,6) | no |  | CHECK rate > 0 |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, currency_code, rate_date)`
- `foreign key (company_id, currency_code) references company_currencies (company_id, currency_code) on delete restrict`

#### `payment_terms`

Condición de pago; el detalle está en `payment_term_lines`.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `name` | text | no |  |  |
| `is_active` | boolean | no | `true` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, name)`

#### `payment_term_lines`

La suma de `percentage` = 100 se valida en el servicio (`422 PERCENT_SUM_NOT_100`); un trigger diferido sería posible pero la suma sobre filas hijas editadas por lote complica los `PATCH`. (En la API el campo se llama `percent`.)

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `payment_term_id` | uuid | no |  |  |
| `seq` | smallint | no |  | CHECK seq > 0 |
| `percentage` | numeric(9,4) | no |  | CHECK percentage > 0 and percentage <= 100 |
| `days` | integer | no | `0` | CHECK days >= 0 |
| `end_of_month` | boolean | no | `false` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (payment_term_id, seq)`
- `foreign key (company_id, payment_term_id) references payment_terms (company_id, id) on delete cascade`

#### `payment_methods`

`kind` coincide con el contrato de la API (`cash|transfer|card|promissory_note|other`).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `code` | text | no |  |  |
| `name` | text | no |  |  |
| `kind` | text | no |  | CHECK kind in ('cash', 'transfer', 'card', 'promissory_note', 'other') |
| `is_active` | boolean | no | `true` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, code)`

#### `partners`

Tercero único cliente/proveedor (ADR-020); `CHECK (is_customer OR is_supplier)`. R-14: `tax_id_norm` y `enforce_tax_id_unique` los mantiene un trigger (normaliza el NIF y copia el ajuste de la empresa); el índice único parcial `ux_partners_tax_id_block` los usa. Así la unicidad con `block` la garantiza la BD y no hay carrera entre dos altas simultáneas. Cambiar el ajuste a `block` reevalúa los terceros y falla si hay duplicados.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `code` | text | no |  |  |
| `name` | text | no |  | CHECK length(btrim(name)) > 0 |
| `trade_name` | text | sí |  |  |
| `tax_id` | text | sí |  |  |
| `tax_id_norm` | text | sí |  |  |
| `enforce_tax_id_unique` | boolean | no | `false` |  |
| `is_customer` | boolean | no | `false` |  |
| `is_supplier` | boolean | no | `false` |  |
| `email` | text | sí |  |  |
| `phone` | text | sí |  |  |
| `website` | text | sí |  |  |
| `currency_code` | char(3) | sí |  | FK → currencies(code) |
| `customer_payment_term_id` | uuid | sí |  |  |
| `customer_payment_method_id` | uuid | sí |  |  |
| `supplier_payment_term_id` | uuid | sí |  |  |
| `supplier_payment_method_id` | uuid | sí |  |  |
| `credit_limit` | numeric(19,4) | sí |  | CHECK credit_limit is null or credit_limit >= 0 |
| `salesperson_id` | uuid | sí |  | FK → users(id) on delete restrict |
| `notes` | text | sí |  |  |
| `is_active` | boolean | no | `true` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, code)`
- `check (is_customer or is_supplier)`
- `foreign key (company_id, customer_payment_term_id) references payment_terms (company_id, id) on delete restrict`
- `foreign key (company_id, customer_payment_method_id) references payment_methods (company_id, id) on delete restrict`
- `foreign key (company_id, supplier_payment_term_id) references payment_terms (company_id, id) on delete restrict`
- `foreign key (company_id, supplier_payment_method_id) references payment_methods (company_id, id) on delete restrict`

Índices:
- `ux_partners_tax_id_block` (único) (company_id, tax_id_norm) where enforce_tax_id_unique and tax_id_norm is not null
- `ix_partners_tax_id` (company_id, tax_id_norm) where tax_id_norm is not null
- `ix_partners_name_trgm` using gin (name gin_trgm_ops)
- `ix_partners_code_trgm` using gin (code gin_trgm_ops)
- `ix_partners_customers` (company_id, name) where is_customer
- `ix_partners_suppliers` (company_id, name) where is_supplier

#### `partner_addresses`

Tipos `billing`/`delivery` (contrato de la API; la arquitectura decía `fiscal`, ver Incoherencias). `UNIQUE (company_id, partner_id, id)` permite que los documentos referencien una dirección **del propio tercero** con FK compuesta.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `partner_id` | uuid | no |  |  |
| `type` | text | no |  | CHECK type in ('billing', 'delivery') |
| `label` | text | sí |  |  |
| `street` | text | no |  |  |
| `street2` | text | sí |  |  |
| `city` | text | no |  |  |
| `postal_code` | text | sí |  |  |
| `province` | text | sí |  |  |
| `country_code` | char(2) | no |  | CHECK country_code ~ '^[A-Z]{2}$' |
| `is_default` | boolean | no | `false` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, partner_id, id)`
- `foreign key (company_id, partner_id) references partners (company_id, id) on delete cascade`

Índices:
- `ix_partner_addresses_partner` (company_id, partner_id)
- `ux_partner_addresses_default` (único) (partner_id, type) where is_default

#### `partner_contacts`

Un único contacto principal por tercero (índice parcial).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `partner_id` | uuid | no |  |  |
| `name` | text | no |  |  |
| `role` | text | sí |  |  |
| `email` | text | sí |  |  |
| `phone` | text | sí |  |  |
| `is_primary` | boolean | no | `false` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `foreign key (company_id, partner_id) references partners (company_id, id) on delete cascade`

Índices:
- `ix_partner_contacts_partner` (company_id, partner_id)
- `ux_partner_contacts_primary` (único) (partner_id) where is_primary

#### `partner_bank_accounts`

IBAN en mayúsculas sin espacios (la validación mod-97 la hace el servicio).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `partner_id` | uuid | no |  |  |
| `iban` | text | no |  | CHECK iban ~ '^[A-Z]{2}[0-9A-Z]{13,32}$' |
| `bic` | text | sí |  |  |
| `holder` | text | sí |  |  |
| `is_default` | boolean | no | `false` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (partner_id, iban)`
- `foreign key (company_id, partner_id) references partners (company_id, id) on delete cascade`

Índices:
- `ix_partner_bank_accounts_partner` (company_id, partner_id)
- `ux_partner_bank_default` (único) (partner_id) where is_default

#### `product_categories`

Árbol con `parent_id` y `path` materializado (`/id/id/`) para pedir descendientes con `path LIKE '/…/%'` usando el índice `text_pattern_ops`. El nombre es único bajo el mismo padre (índice con `coalesce` para que la raíz también cuente). El ciclo (`409 CATEGORY_CYCLE`) lo evita el servicio.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `parent_id` | uuid | sí |  |  |
| `name` | text | no |  |  |
| `path` | text | no |  |  |
| `depth` | smallint | no | `1` | CHECK depth >= 1 |
| `is_active` | boolean | no | `true` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `foreign key (company_id, parent_id) references product_categories (company_id, id) on delete restrict`
- `check (parent_id is null or parent_id <> id)`

Índices:
- `ix_product_categories_path` (company_id, path text_pattern_ops)
- `ix_product_categories_parent` (company_id, parent_id)

#### `products`

`type` ∈ storable/consumable/service; solo los almacenables admiten movimientos (trigger `fn_check_stock_move`). Dos índices trigram (`gin_trgm_ops`) sirven a la búsqueda `q` (R-12). `standard_cost` es el coste inicial; el coste vigente vive en `product_costs`. La columna sigue siendo `NOT NULL`: el API lo devuelve `null` a quien no tiene `masterdata.product.view_cost` (revision S3). Esa revision no cambia el esquema (sin migraciones nuevas).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `sku` | text | no |  | CHECK length(btrim(sku)) > 0 |
| `name` | text | no |  | CHECK length(btrim(name)) > 0 |
| `description` | text | sí |  |  |
| `type` | text | no |  | CHECK type in ('storable', 'consumable', 'service') |
| `category_id` | uuid | sí |  |  |
| `uom_id` | uuid | no |  |  |
| `purchase_uom_id` | uuid | sí |  |  |
| `sale_price` | numeric(19,6) | no | `0` | CHECK sale_price >= 0 |
| `standard_cost` | numeric(19,6) | no | `0` | CHECK standard_cost >= 0 |
| `barcode` | text | sí |  |  |
| `image_url` | text | sí |  |  |
| `notes` | text | sí |  |  |
| `is_active` | boolean | no | `true` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, sku)`
- `foreign key (company_id, category_id) references product_categories (company_id, id) on delete restrict`
- `foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict`
- `foreign key (company_id, purchase_uom_id) references uoms (company_id, id) on delete restrict`

Índices:
- `ux_products_barcode` (único) (company_id, barcode) where barcode is not null
- `ix_products_category` (company_id, category_id)
- `ix_products_name_trgm` using gin (name gin_trgm_ops)
- `ix_products_sku_trgm` using gin (sku gin_trgm_ops)
- `ix_products_active_type` (company_id, type) where is_active

#### `product_taxes`

El campo `scope` forma parte de la FK compuesta al impuesto: no se puede asignar un impuesto de compra como de venta.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `product_id` | uuid | no |  |  |
| `tax_id` | uuid | no |  |  |
| `scope` | text | no |  | CHECK scope in ('sale', 'purchase') |

Restricciones de tabla:
- `primary key (product_id, tax_id)`
- `foreign key (company_id, product_id) references products (company_id, id) on delete cascade`
- `foreign key (company_id, tax_id, scope) references taxes (company_id, id, scope) on delete restrict`

Índices:
- `ix_product_taxes_tax` (company_id, tax_id)

### Tablas de Inventario (inventory)

#### `warehouses`

`allow_negative_stock` lo consulta el trigger de `stock_levels` (RF-INV-012).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `code` | text | no |  |  |
| `name` | text | no |  |  |
| `street` | text | sí |  |  |
| `street2` | text | sí |  |  |
| `city` | text | sí |  |  |
| `postal_code` | text | sí |  |  |
| `province` | text | sí |  |  |
| `country_code` | char(2) | sí |  | CHECK country_code ~ '^[A-Z]{2}$' |
| `allow_negative_stock` | boolean | no | `false` |  |
| `is_active` | boolean | no | `true` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, code)`

#### `company_settings`

1:1 con `companies`. Los ajustes de la API (`SettingsOut`) combinan esta tabla con `locale/timezone/date_format` de `companies`.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  | PK; FK → companies(id) on delete restrict |
| `default_prices_include_tax` | boolean | no | `false` |  |
| `tax_id_uniqueness` | text | no | `'warn'` | CHECK tax_id_uniqueness in ('warn', 'block') |
| `tax_rounding` | text | no | `'document'` | CHECK tax_rounding in ('document', 'line') |
| `session_idle_minutes` | integer | no | `30` | CHECK session_idle_minutes between 5 and 480 |
| `default_warehouse_id` | uuid | sí |  |  |
| `default_payment_term_id` | uuid | sí |  |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `foreign key (company_id, default_warehouse_id) references warehouses (company_id, id) on delete restrict`
- `foreign key (company_id, default_payment_term_id) references payment_terms (company_id, id) on delete restrict`

#### `product_costs`

Coste medio ponderado por producto y empresa (SA-10). `qty_total` puede ser negativa si algún almacén permite stock negativo. Se inicializa desde `products.standard_cost`.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `product_id` | uuid | no |  |  |
| `avg_cost` | numeric(19,6) | no | `0` | CHECK avg_cost >= 0 |
| `qty_total` | numeric(18,6) | no | `0` |  |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `primary key (company_id, product_id)`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`

#### `stock_levels`

Saldo materializado, caché transaccional de `SUM(stock_moves)` (ADR-011). El trigger `fn_check_stock_level` rechaza saldo negativo en almacenes sin `allow_negative_stock` (defensa en BD además del `409 INSUFFICIENT_STOCK` del servicio). PK `(company_id, product_id, warehouse_id)`: la lectura puntual del saldo y el `FOR UPDATE` usan la propia PK.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `product_id` | uuid | no |  |  |
| `warehouse_id` | uuid | no |  |  |
| `qty_on_hand` | numeric(18,6) | no | `0` |  |
| `qty_reserved` | numeric(18,6) | no | `0` | CHECK qty_reserved >= 0 |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `primary key (company_id, product_id, warehouse_id)`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict`

Índices:
- `ix_stock_levels_warehouse` (company_id, warehouse_id)
- `ix_stock_levels_negative` (company_id) where qty_on_hand <= 0

#### `stock_moves`

**Inmutable** (R-09): trigger `BEFORE UPDATE/DELETE` por fila y `BEFORE TRUNCATE`, y el rol de la aplicación solo tiene `SELECT/INSERT`. `quantity > 0` siempre; el signo es `direction` (columna generada a partir del tipo), así `SUM(quantity*direction)` es el stock. `seq` (identity) da un orden total estable para el kardex incluso con la misma fecha. `avg_cost_after` guarda el coste medio tras el movimiento (lo pide `KardexOut`). Las correcciones son movimientos inversos con `reversed_move_id` (un movimiento solo se puede revertir una vez: índice único parcial). `source_*` es polimórfico a propósito (el origen puede ser entrega, recepción, ajuste o, en F2, transferencia/devolución) y por eso no lleva FK.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `seq` | bigint | no |  | generated always as identity |
| `company_id` | uuid | no |  |  |
| `product_id` | uuid | no |  |  |
| `warehouse_id` | uuid | no |  |  |
| `move_type` | text | no |  | CHECK move_type in ( 'purchase_in', 'sale_out', 'adjustment_in', 'adjustment_out', 'transfer_out', 'transfer_in', 'customer_return_in', 'supplier_return_out') |
| `direction` | smallint | no |  | generated always as ( case when move_type in ('purchase_in', 'adjustment_in', 'transfer_in', 'customer_return_in') then 1 else -1 end ) stored |
| `quantity` | numeric(18,6) | no |  | CHECK quantity > 0 |
| `unit_cost` | numeric(19,6) | no |  | CHECK unit_cost >= 0 |
| `total_value` | numeric(19,4) | no |  | CHECK total_value >= 0 |
| `avg_cost_after` | numeric(19,6) | no |  | CHECK avg_cost_after >= 0 |
| `move_date` | date | no |  |  |
| `source_type` | text | no |  | CHECK source_type in ( 'sales_delivery', 'purchase_receipt', 'inventory_adjustment', 'stock_transfer', 'sales_return', 'supplier_return') |
| `source_id` | uuid | no |  |  |
| `source_line_id` | uuid | sí |  |  |
| `reversed_move_id` | uuid | sí |  |  |
| `created_at` | timestamptz | no | `now()` |  |
| `created_by` | uuid | sí |  | FK → users(id) on delete restrict |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (seq)`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict`
- `foreign key (company_id, reversed_move_id) references stock_moves (company_id, id) on delete restrict`

Índices:
- `ix_stock_moves_kardex` (company_id, product_id, warehouse_id, move_date, seq)
- `ix_stock_moves_source` (company_id, source_type, source_id)
- `ix_stock_moves_date` (company_id, move_date desc, seq desc)
- `ux_stock_moves_reversed` (único) (company_id, reversed_move_id) where reversed_move_id is not null
- `ix_stock_moves_warehouse` (company_id, warehouse_id)

#### `stock_reservations`

Una reserva activa por línea de pedido (índice único parcial). `quantity` baja al consumirse con el albarán; al llegar a 0 pasa a `consumed`.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `order_line_id` | uuid | no |  |  |
| `product_id` | uuid | no |  |  |
| `warehouse_id` | uuid | no |  |  |
| `quantity` | numeric(18,6) | no |  | CHECK quantity >= 0 |
| `status` | text | no | `'active'` | CHECK status in ('active', 'consumed', 'released') |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `foreign key (company_id, order_line_id) references sales_order_lines (company_id, id) on delete restrict`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict`
- `check (status <> 'active' or quantity > 0)`

Índices:
- `ux_stock_reservations_active_line` (único) (company_id, order_line_id) where status = 'active'
- `ix_stock_reservations_stock` (company_id, product_id, warehouse_id) where status = 'active'

#### `inventory_adjustments`

Numerado al crear (nunca se borra, se anula). El motivo es obligatorio (CHECK ≥ 3 caracteres, RF-INV-007). Confirmar exige el permiso `inventory.adjustment.approve` (servicio).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `series_id` | uuid | no |  |  |
| `fiscal_year_id` | uuid | no |  |  |
| `number_seq` | bigint | no |  |  |
| `number` | text | no |  |  |
| `warehouse_id` | uuid | no |  |  |
| `adjustment_date` | date | no |  |  |
| `reason` | text | no |  | CHECK length(btrim(reason)) >= 3 |
| `status` | text | no | `'draft'` | CHECK status in ('draft', 'confirmed', 'cancelled') |
| `notes` | text | sí |  |  |
| `confirmed_at` | timestamptz | sí |  |  |
| `confirmed_by` | uuid | sí |  | FK → users(id) on delete restrict |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, series_id, number)`
- `unique (company_id, series_id, fiscal_year_id, number_seq)`
- `foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict`
- `foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict`
- `foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict`
- `check ((status = 'confirmed') = (confirmed_at is not null))`

Índices:
- `ix_inventory_adjustments_list` (company_id, adjustment_date desc, id desc)
- `ix_inventory_adjustments_status` (company_id, status, adjustment_date desc)
- `ix_inventory_adjustments_wh` (company_id, warehouse_id)

#### `inventory_adjustment_lines`

`quantity_delta` con signo y ≠ 0; `unit_cost` solo tiene sentido en entradas (CHECK).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `adjustment_id` | uuid | no |  |  |
| `line_no` | integer | no |  | CHECK line_no > 0 |
| `product_id` | uuid | no |  |  |
| `quantity_delta` | numeric(18,6) | no |  | CHECK quantity_delta <> 0 |
| `unit_cost` | numeric(19,6) | sí |  | CHECK unit_cost is null or unit_cost >= 0 |
| `note` | text | sí |  |  |
| `created_at` | timestamptz | no | `now()` |  |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (adjustment_id, line_no)`
- `unique (adjustment_id, product_id)`
- `foreign key (company_id, adjustment_id) references inventory_adjustments (company_id, id) on delete cascade`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `check (unit_cost is null or quantity_delta > 0)`

Índices:
- `ix_inventory_adjustment_lines_adj` (company_id, adjustment_id)
- `ix_inventory_adjustment_lines_product` (company_id, product_id)

### Tablas de Ventas (sales)

#### `sales_quotes`

`expired` no se guarda: se calcula (`status='sent' AND valid_until < hoy`, ADR-021.6). `partner_snapshot` (R-10) se rellena al emitir.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `series_id` | uuid | no |  |  |
| `fiscal_year_id` | uuid | no |  |  |
| `number_seq` | bigint | no |  |  |
| `number` | text | no |  |  |
| `partner_id` | uuid | no |  |  |
| `quote_date` | date | no |  |  |
| `valid_until` | date | no |  |  |
| `status` | text | no | `'draft'` | CHECK status in ('draft', 'sent', 'accepted', 'rejected', 'cancelled') |
| `currency_code` | char(3) | no |  | FK → currencies(code) |
| `exchange_rate` | numeric(19,6) | no | `1` | CHECK exchange_rate > 0 |
| `prices_include_tax` | boolean | no |  |  |
| `payment_term_id` | uuid | sí |  |  |
| `payment_method_id` | uuid | sí |  |  |
| `billing_address_id` | uuid | sí |  |  |
| `delivery_address_id` | uuid | sí |  |  |
| `notes` | text | sí |  |  |
| `internal_notes` | text | sí |  |  |
| `partner_snapshot` | jsonb | sí |  |  |
| `amount_net` | numeric(19,4) | no | `0` |  |
| `amount_tax` | numeric(19,4) | no | `0` |  |
| `amount_total` | numeric(19,4) | no | `0` |  |
| `salesperson_id` | uuid | sí |  | FK → users(id) on delete restrict |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `check (amount_total = amount_net + amount_tax)`
- `unique (company_id, id)`
- `unique (company_id, series_id, number)`
- `unique (company_id, series_id, fiscal_year_id, number_seq)`
- `foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict`
- `foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id) references partners (company_id, id) on delete restrict`
- `foreign key (company_id, payment_term_id) references payment_terms (company_id, id) on delete restrict`
- `foreign key (company_id, payment_method_id) references payment_methods (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id, billing_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `foreign key (company_id, partner_id, delivery_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `check (valid_until >= quote_date)`

Índices:
- `ix_sales_quotes_list` (company_id, quote_date desc, id desc)
- `ix_sales_quotes_partner` (company_id, partner_id, quote_date desc)
- `ix_sales_quotes_status` (company_id, status, quote_date desc)

#### `sales_quote_lines`

`line_net` = `round(cantidad × precio × (1 − dto/100), 4)`; con `prices_include_tax` es el importe con impuestos (§8.5). `product_id` nullable para líneas libres. Las líneas llevan solo `created_at/updated_at`: el control optimista (`version`) es del documento, porque el contrato de la API reemplaza el conjunto de líneas.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `quote_id` | uuid | no |  |  |
| `line_no` | integer | no |  | CHECK line_no > 0 |
| `product_id` | uuid | sí |  |  |
| `description` | text | no |  |  |
| `quantity` | numeric(18,6) | no |  | CHECK quantity > 0 |
| `uom_id` | uuid | no |  |  |
| `unit_price` | numeric(19,6) | no |  | CHECK unit_price >= 0 |
| `discount_pct` | numeric(9,4) | no | `0` | CHECK discount_pct between 0 and 100 |
| `line_net` | numeric(19,4) | no |  |  |
| `created_at` | timestamptz | no | `now()` |  |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (quote_id, line_no)`
- `foreign key (company_id, quote_id) references sales_quotes (company_id, id) on delete cascade`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict`

Índices:
- `ix_sales_quote_lines_quote` (company_id, quote_id)
- `ix_sales_quote_lines_product` (company_id, product_id)

#### `sales_quote_line_taxes`

Un impuesto por fila, con instantánea de nombre y tasa (R-10). `tax_scope` fijo a `sale` + FK compuesta ⇒ solo impuestos de venta.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `line_id` | uuid | no |  |  |
| `tax_id` | uuid | no |  |  |
| `tax_scope` | text | no | `'sale'` | CHECK tax_scope = 'sale' |
| `tax_name` | text | no |  |  |
| `tax_rate` | numeric(9,4) | no |  |  |

Restricciones de tabla:
- `primary key (line_id, tax_id)`
- `foreign key (company_id, line_id) references sales_quote_lines (company_id, id) on delete cascade`
- `foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict`

Índices:
- `ix_sales_quote_line_taxes_tax` (company_id, tax_id)

#### `sales_orders`

`delivery_status` e `invoice_status` se guardan derivados de las cantidades de línea (§8.4) para poder filtrar el listado. Índice único parcial: un presupuesto solo se convierte una vez (`409 ALREADY_CONVERTED`).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `series_id` | uuid | no |  |  |
| `fiscal_year_id` | uuid | no |  |  |
| `number_seq` | bigint | no |  |  |
| `number` | text | no |  |  |
| `partner_id` | uuid | no |  |  |
| `order_date` | date | no |  |  |
| `quote_id` | uuid | sí |  |  |
| `warehouse_id` | uuid | no |  |  |
| `promised_date` | date | sí |  |  |
| `status` | text | no | `'draft'` | CHECK status in ('draft', 'confirmed', 'closed', 'cancelled') |
| `delivery_status` | text | no | `'pending'` | CHECK delivery_status in ('pending', 'partial', 'delivered') |
| `invoice_status` | text | no | `'pending'` | CHECK invoice_status in ('pending', 'partial', 'invoiced') |
| `cancel_reason` | text | sí |  |  |
| `currency_code` | char(3) | no |  | FK → currencies(code) |
| `exchange_rate` | numeric(19,6) | no | `1` | CHECK exchange_rate > 0 |
| `prices_include_tax` | boolean | no |  |  |
| `payment_term_id` | uuid | sí |  |  |
| `payment_method_id` | uuid | sí |  |  |
| `billing_address_id` | uuid | sí |  |  |
| `delivery_address_id` | uuid | sí |  |  |
| `notes` | text | sí |  |  |
| `internal_notes` | text | sí |  |  |
| `partner_snapshot` | jsonb | sí |  |  |
| `amount_net` | numeric(19,4) | no | `0` |  |
| `amount_tax` | numeric(19,4) | no | `0` |  |
| `amount_total` | numeric(19,4) | no | `0` |  |
| `salesperson_id` | uuid | sí |  | FK → users(id) on delete restrict |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `check (amount_total = amount_net + amount_tax)`
- `unique (company_id, id)`
- `unique (company_id, id, partner_id)`
- `unique (company_id, series_id, number)`
- `unique (company_id, series_id, fiscal_year_id, number_seq)`
- `foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict`
- `foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id) references partners (company_id, id) on delete restrict`
- `foreign key (company_id, payment_term_id) references payment_terms (company_id, id) on delete restrict`
- `foreign key (company_id, payment_method_id) references payment_methods (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id, billing_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `foreign key (company_id, partner_id, delivery_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `foreign key (company_id, quote_id) references sales_quotes (company_id, id) on delete restrict`
- `foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict`
- `check (status <> 'cancelled' or cancel_reason is not null)`

Índices:
- `ix_sales_orders_list` (company_id, order_date desc, id desc)
- `ix_sales_orders_partner` (company_id, partner_id, order_date desc)
- `ix_sales_orders_status` (company_id, status, order_date desc)
- `ix_sales_orders_pending_delivery` (company_id, promised_date) where status = 'confirmed' and delivery_status <> 'delivered'
- `ux_sales_orders_quote` (único) (company_id, quote_id) where quote_id is not null and status <> 'cancelled'

#### `sales_order_lines`

`qty_delivered`/`qty_invoiced` con CHECK `≤ quantity` ⇒ la BD garantiza `QUANTITY_EXCEEDS_PENDING` incluso con dos usuarios simultáneos (la actualización falla en el segundo).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `order_id` | uuid | no |  |  |
| `quote_line_id` | uuid | sí |  |  |
| `line_no` | integer | no |  | CHECK line_no > 0 |
| `product_id` | uuid | sí |  |  |
| `description` | text | no |  |  |
| `quantity` | numeric(18,6) | no |  | CHECK quantity > 0 |
| `uom_id` | uuid | no |  |  |
| `unit_price` | numeric(19,6) | no |  | CHECK unit_price >= 0 |
| `discount_pct` | numeric(9,4) | no | `0` | CHECK discount_pct between 0 and 100 |
| `line_net` | numeric(19,4) | no |  |  |
| `created_at` | timestamptz | no | `now()` |  |
| `updated_at` | timestamptz | no | `now()` |  |
| `qty_delivered` | numeric(18,6) | no | `0` |  |
| `qty_invoiced` | numeric(18,6) | no | `0` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (order_id, line_no)`
- `foreign key (company_id, order_id) references sales_orders (company_id, id) on delete cascade`
- `foreign key (company_id, quote_line_id) references sales_quote_lines (company_id, id) on delete restrict`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict`
- `check (qty_delivered >= 0 and qty_delivered <= quantity)`
- `check (qty_invoiced >= 0 and qty_invoiced <= quantity)`

Índices:
- `ix_sales_order_lines_order` (company_id, order_id)
- `ix_sales_order_lines_product` (company_id, product_id)
- `ix_sales_order_lines_quote_line` (company_id, quote_line_id) where quote_line_id is not null

#### `sales_order_line_taxes`

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `line_id` | uuid | no |  |  |
| `tax_id` | uuid | no |  |  |
| `tax_scope` | text | no | `'sale'` | CHECK tax_scope = 'sale' |
| `tax_name` | text | no |  |  |
| `tax_rate` | numeric(9,4) | no |  |  |

Restricciones de tabla:
- `primary key (line_id, tax_id)`
- `foreign key (company_id, line_id) references sales_order_lines (company_id, id) on delete cascade`
- `foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict`

Índices:
- `ix_sales_order_line_taxes_tax` (company_id, tax_id)

#### `sales_deliveries`

FK compuesta `(order_id, partner_id)` ⇒ el albarán es siempre del mismo cliente que el pedido. Validar (borrador → validated) genera los movimientos `sale_out` en la misma transacción.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `series_id` | uuid | no |  |  |
| `fiscal_year_id` | uuid | no |  |  |
| `number_seq` | bigint | no |  |  |
| `number` | text | no |  |  |
| `order_id` | uuid | no |  |  |
| `partner_id` | uuid | no |  |  |
| `warehouse_id` | uuid | no |  |  |
| `delivery_date` | date | no |  |  |
| `status` | text | no | `'draft'` | CHECK status in ('draft', 'validated', 'cancelled') |
| `delivery_address_id` | uuid | sí |  |  |
| `notes` | text | sí |  |  |
| `validated_at` | timestamptz | sí |  |  |
| `validated_by` | uuid | sí |  | FK → users(id) on delete restrict |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, series_id, number)`
- `unique (company_id, series_id, fiscal_year_id, number_seq)`
- `foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict`
- `foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict`
- `foreign key (company_id, order_id, partner_id) references sales_orders (company_id, id, partner_id) on delete restrict`
- `foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id, delivery_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `check ((status = 'validated') = (validated_at is not null))`

Índices:
- `ix_sales_deliveries_list` (company_id, delivery_date desc, id desc)
- `ix_sales_deliveries_order` (company_id, order_id)
- `ix_sales_deliveries_partner` (company_id, partner_id, delivery_date desc)
- `ix_sales_deliveries_status` (company_id, status, delivery_date desc)

#### `sales_delivery_lines`

`quantity` (unidad de la línea) y `quantity_base` (unidad base, la que se mueve). Trigger `fn_child_guard`: no se tocan líneas de un albarán ya validado.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `delivery_id` | uuid | no |  |  |
| `line_no` | integer | no |  | CHECK line_no > 0 |
| `order_line_id` | uuid | no |  |  |
| `product_id` | uuid | no |  |  |
| `uom_id` | uuid | no |  |  |
| `quantity` | numeric(18,6) | no |  | CHECK quantity > 0 |
| `quantity_base` | numeric(18,6) | no |  | CHECK quantity_base > 0 |
| `created_at` | timestamptz | no | `now()` |  |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (delivery_id, line_no)`
- `foreign key (company_id, delivery_id) references sales_deliveries (company_id, id) on delete cascade`
- `foreign key (company_id, order_line_id) references sales_order_lines (company_id, id) on delete restrict`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict`

Índices:
- `ix_sales_delivery_lines_delivery` (company_id, delivery_id)
- `ix_sales_delivery_lines_order_line` (company_id, order_line_id)
- `ix_sales_delivery_lines_product` (company_id, product_id)

#### `sales_invoices`

Facturas y rectificativas (`invoice_type`). `number` NULL en borrador, obligatorio al confirmar (CHECK `(status='draft') = (number is null)`; ADR-010). `payment_status` no incluye `overdue` (se calcula con los vencimientos). La rectificativa referencia a su original con FK compuesta `(rectified_invoice_id, partner_id)` ⇒ mismo tercero. Trigger `fn_invoice_header_guard`: confirmada = inmutable salvo `amount_residual`/`payment_status` (R-09). Importes de la rectificativa en positivo (signo semántico, §8.4).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `series_id` | uuid | sí |  |  |
| `fiscal_year_id` | uuid | sí |  |  |
| `number_seq` | bigint | sí |  |  |
| `number` | text | sí |  |  |
| `invoice_type` | text | no | `'invoice'` | CHECK invoice_type in ('invoice', 'credit_note') |
| `partner_id` | uuid | no |  |  |
| `invoice_date` | date | no |  |  |
| `due_date` | date | sí |  |  |
| `status` | text | no | `'draft'` | CHECK status in ('draft', 'confirmed') |
| `payment_status` | text | no | `'pending'` | CHECK payment_status in ('pending', 'partial', 'paid') |
| `amount_residual` | numeric(19,4) | no | `0` | CHECK amount_residual >= 0 |
| `rectified_invoice_id` | uuid | sí |  |  |
| `rectification_reason` | text | sí |  |  |
| `confirmed_at` | timestamptz | sí |  |  |
| `confirmed_by` | uuid | sí |  | FK → users(id) on delete restrict |
| `currency_code` | char(3) | no |  | FK → currencies(code) |
| `exchange_rate` | numeric(19,6) | no | `1` | CHECK exchange_rate > 0 |
| `prices_include_tax` | boolean | no |  |  |
| `payment_term_id` | uuid | sí |  |  |
| `payment_method_id` | uuid | sí |  |  |
| `billing_address_id` | uuid | sí |  |  |
| `delivery_address_id` | uuid | sí |  |  |
| `notes` | text | sí |  |  |
| `internal_notes` | text | sí |  |  |
| `partner_snapshot` | jsonb | sí |  |  |
| `amount_net` | numeric(19,4) | no | `0` |  |
| `amount_tax` | numeric(19,4) | no | `0` |  |
| `amount_total` | numeric(19,4) | no | `0` |  |
| `salesperson_id` | uuid | sí |  | FK → users(id) on delete restrict |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `check (amount_total = amount_net + amount_tax)`
- `unique (company_id, id)`
- `unique (company_id, id, partner_id)`
- `unique (company_id, series_id, number)`
- `unique (company_id, series_id, fiscal_year_id, number_seq)`
- `foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict`
- `foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id) references partners (company_id, id) on delete restrict`
- `foreign key (company_id, payment_term_id) references payment_terms (company_id, id) on delete restrict`
- `foreign key (company_id, payment_method_id) references payment_methods (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id, billing_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `foreign key (company_id, partner_id, delivery_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `foreign key (company_id, rectified_invoice_id, partner_id) references sales_invoices (company_id, id, partner_id) on delete restrict`
- `check ((number is null) = (number_seq is null) and (number is null) = (series_id is null) and (series_id is null) = (fiscal_year_id is null))`
- `check ((status = 'draft') = (number is null))`
- `check (status = 'draft' or (partner_snapshot is not null and confirmed_at is not null and due_date is not null))`
- `check ((invoice_type = 'credit_note') = (rectified_invoice_id is not null))`
- `check (invoice_type <> 'credit_note' or rectification_reason is not null)`
- `check (amount_residual <= amount_total)`
- `check (due_date is null or due_date >= invoice_date)`

Índices:
- `ix_sales_invoices_list` (company_id, invoice_date desc, id desc)
- `ix_sales_invoices_partner` (company_id, partner_id, invoice_date desc)
- `ix_sales_invoices_status` (company_id, status, invoice_date desc)
- `ix_sales_invoices_open` (company_id, partner_id, due_date) where status = 'confirmed' and amount_residual > 0
- `ix_sales_invoices_rectified` (company_id, rectified_invoice_id) where rectified_invoice_id is not null
- `ix_sales_invoices_number_trgm` using gin (number gin_trgm_ops)

#### `sales_invoice_lines`

`rectified_line_id` enlaza línea de rectificativa con línea de la factura original. `order_line_id` y `delivery_line_id` dan la trazabilidad "documentos relacionados". Inmutables tras confirmar (trigger).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `invoice_id` | uuid | no |  |  |
| `order_line_id` | uuid | sí |  |  |
| `delivery_line_id` | uuid | sí |  |  |
| `rectified_line_id` | uuid | sí |  |  |
| `line_no` | integer | no |  | CHECK line_no > 0 |
| `product_id` | uuid | sí |  |  |
| `description` | text | no |  |  |
| `quantity` | numeric(18,6) | no |  | CHECK quantity > 0 |
| `uom_id` | uuid | no |  |  |
| `unit_price` | numeric(19,6) | no |  | CHECK unit_price >= 0 |
| `discount_pct` | numeric(9,4) | no | `0` | CHECK discount_pct between 0 and 100 |
| `line_net` | numeric(19,4) | no |  |  |
| `created_at` | timestamptz | no | `now()` |  |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, invoice_id, id)`
- `unique (invoice_id, line_no)`
- `foreign key (company_id, invoice_id) references sales_invoices (company_id, id) on delete cascade`
- `foreign key (company_id, order_line_id) references sales_order_lines (company_id, id) on delete restrict`
- `foreign key (company_id, delivery_line_id) references sales_delivery_lines (company_id, id) on delete restrict`
- `foreign key (company_id, rectified_line_id) references sales_invoice_lines (company_id, id) on delete restrict`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict`

Índices:
- `ix_sales_invoice_lines_invoice` (company_id, invoice_id)
- `ix_sales_invoice_lines_order_line` (company_id, order_line_id) where order_line_id is not null
- `ix_sales_invoice_lines_delivery_line` (company_id, delivery_line_id) where delivery_line_id is not null
- `ix_sales_invoice_lines_product` (company_id, product_id)

#### `sales_invoice_line_taxes`

`invoice_id` está denormalizado a propósito: la FK compuesta `(company_id, invoice_id, line_id)` lo mantiene coherente y evita un doble salto en el trigger de inmutabilidad.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `invoice_id` | uuid | no |  |  |
| `line_id` | uuid | no |  |  |
| `tax_id` | uuid | no |  |  |
| `tax_scope` | text | no | `'sale'` | CHECK tax_scope = 'sale' |
| `tax_name` | text | no |  |  |
| `tax_rate` | numeric(9,4) | no |  |  |

Restricciones de tabla:
- `primary key (line_id, tax_id)`
- `foreign key (company_id, invoice_id, line_id) references sales_invoice_lines (company_id, invoice_id, id) on delete cascade`
- `foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict`

Índices:
- `ix_sales_invoice_line_taxes_invoice` (company_id, invoice_id)
- `ix_sales_invoice_line_taxes_tax` (company_id, tax_id)

#### `sales_invoice_taxes`

Desglose del documento (base sumada por impuesto y cuota redondeada una sola vez, ADR-012). Es la fuente del evento `SalesInvoiceConfirmed` y de los informes de impuestos.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `invoice_id` | uuid | no |  |  |
| `tax_id` | uuid | no |  |  |
| `tax_scope` | text | no | `'sale'` | CHECK tax_scope = 'sale' |
| `tax_name` | text | no |  |  |
| `tax_rate` | numeric(9,4) | no |  |  |
| `base_amount` | numeric(19,4) | no |  |  |
| `tax_amount` | numeric(19,4) | no |  |  |

Restricciones de tabla:
- `primary key (invoice_id, tax_id)`
- `foreign key (company_id, invoice_id) references sales_invoices (company_id, id) on delete cascade`
- `foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict`

Índices:
- `ix_sales_invoice_taxes_invoice` (company_id, invoice_id)
- `ix_sales_invoice_taxes_tax` (company_id, tax_id)

#### `sales_invoice_installments`

Vencimientos con su propio pendiente: sirven al aging de cobros y a `overdue`. Única excepción a la inmutabilidad: `amount_residual`.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `invoice_id` | uuid | no |  |  |
| `seq` | smallint | no |  | CHECK seq > 0 |
| `due_date` | date | no |  |  |
| `amount` | numeric(19,4) | no |  | CHECK amount > 0 |
| `amount_residual` | numeric(19,4) | no |  | CHECK amount_residual >= 0 |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (invoice_id, seq)`
- `foreign key (company_id, invoice_id) references sales_invoices (company_id, id) on delete cascade`
- `check (amount_residual <= amount)`

Índices:
- `ix_sales_invoice_installments_invoice` (company_id, invoice_id)
- `ix_sales_invoice_installments_open` (company_id, due_date) where amount_residual > 0

### Tablas de Compras (purchasing)

#### `purchase_orders`

Numerada al crear. `partner` debe ser proveedor: lo valida el servicio (`422 PARTNER_NOT_SUPPLIER`).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `series_id` | uuid | no |  |  |
| `fiscal_year_id` | uuid | no |  |  |
| `number_seq` | bigint | no |  |  |
| `number` | text | no |  |  |
| `partner_id` | uuid | no |  |  |
| `order_date` | date | no |  |  |
| `warehouse_id` | uuid | no |  |  |
| `expected_date` | date | sí |  |  |
| `status` | text | no | `'draft'` | CHECK status in ('draft', 'confirmed', 'received_partial', 'received', 'closed', 'cancelled') |
| `cancel_reason` | text | sí |  |  |
| `currency_code` | char(3) | no |  | FK → currencies(code) |
| `exchange_rate` | numeric(19,6) | no | `1` | CHECK exchange_rate > 0 |
| `prices_include_tax` | boolean | no |  |  |
| `payment_term_id` | uuid | sí |  |  |
| `payment_method_id` | uuid | sí |  |  |
| `billing_address_id` | uuid | sí |  |  |
| `delivery_address_id` | uuid | sí |  |  |
| `notes` | text | sí |  |  |
| `internal_notes` | text | sí |  |  |
| `partner_snapshot` | jsonb | sí |  |  |
| `amount_net` | numeric(19,4) | no | `0` |  |
| `amount_tax` | numeric(19,4) | no | `0` |  |
| `amount_total` | numeric(19,4) | no | `0` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `check (amount_total = amount_net + amount_tax)`
- `unique (company_id, id)`
- `unique (company_id, id, partner_id)`
- `unique (company_id, series_id, number)`
- `unique (company_id, series_id, fiscal_year_id, number_seq)`
- `foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict`
- `foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id) references partners (company_id, id) on delete restrict`
- `foreign key (company_id, payment_term_id) references payment_terms (company_id, id) on delete restrict`
- `foreign key (company_id, payment_method_id) references payment_methods (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id, billing_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `foreign key (company_id, partner_id, delivery_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict`
- `check (status <> 'cancelled' or cancel_reason is not null)`

Índices:
- `ix_purchase_orders_list` (company_id, order_date desc, id desc)
- `ix_purchase_orders_partner` (company_id, partner_id, order_date desc)
- `ix_purchase_orders_status` (company_id, status, order_date desc)
- `ix_purchase_orders_incoming` (company_id, expected_date) where status in ('confirmed', 'received_partial')

#### `purchase_order_lines`

`qty_received`/`qty_invoiced` con CHECK `≤ quantity`. "Pendiente de recibir" = `SUM(quantity − qty_received)` de órdenes `confirmed/received_partial` (índice parcial sobre la cabecera).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `order_id` | uuid | no |  |  |
| `line_no` | integer | no |  | CHECK line_no > 0 |
| `product_id` | uuid | sí |  |  |
| `description` | text | no |  |  |
| `quantity` | numeric(18,6) | no |  | CHECK quantity > 0 |
| `uom_id` | uuid | no |  |  |
| `unit_price` | numeric(19,6) | no |  | CHECK unit_price >= 0 |
| `discount_pct` | numeric(9,4) | no | `0` | CHECK discount_pct between 0 and 100 |
| `line_net` | numeric(19,4) | no |  |  |
| `created_at` | timestamptz | no | `now()` |  |
| `updated_at` | timestamptz | no | `now()` |  |
| `qty_received` | numeric(18,6) | no | `0` |  |
| `qty_invoiced` | numeric(18,6) | no | `0` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (order_id, line_no)`
- `foreign key (company_id, order_id) references purchase_orders (company_id, id) on delete cascade`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict`
- `check (qty_received >= 0 and qty_received <= quantity)`
- `check (qty_invoiced >= 0 and qty_invoiced <= quantity)`

Índices:
- `ix_purchase_order_lines_order` (company_id, order_id)
- `ix_purchase_order_lines_product` (company_id, product_id)

#### `purchase_order_line_taxes`

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `line_id` | uuid | no |  |  |
| `tax_id` | uuid | no |  |  |
| `tax_scope` | text | no | `'purchase'` | CHECK tax_scope = 'purchase' |
| `tax_name` | text | no |  |  |
| `tax_rate` | numeric(9,4) | no |  |  |

Restricciones de tabla:
- `primary key (line_id, tax_id)`
- `foreign key (company_id, line_id) references purchase_order_lines (company_id, id) on delete cascade`
- `foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict`

Índices:
- `ix_purchase_order_line_taxes_tax` (company_id, tax_id)

#### `purchase_receipts`

Igual que el albarán de venta; las líneas llevan `unit_cost` (precio neto en moneda base y unidad base) que alimenta el coste medio.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `series_id` | uuid | no |  |  |
| `fiscal_year_id` | uuid | no |  |  |
| `number_seq` | bigint | no |  |  |
| `number` | text | no |  |  |
| `order_id` | uuid | no |  |  |
| `partner_id` | uuid | no |  |  |
| `warehouse_id` | uuid | no |  |  |
| `receipt_date` | date | no |  |  |
| `supplier_delivery_note` | text | sí |  |  |
| `status` | text | no | `'draft'` | CHECK status in ('draft', 'validated', 'cancelled') |
| `notes` | text | sí |  |  |
| `validated_at` | timestamptz | sí |  |  |
| `validated_by` | uuid | sí |  | FK → users(id) on delete restrict |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, series_id, number)`
- `unique (company_id, series_id, fiscal_year_id, number_seq)`
- `foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict`
- `foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict`
- `foreign key (company_id, order_id, partner_id) references purchase_orders (company_id, id, partner_id) on delete restrict`
- `foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict`
- `check ((status = 'validated') = (validated_at is not null))`

Índices:
- `ix_purchase_receipts_list` (company_id, receipt_date desc, id desc)
- `ix_purchase_receipts_order` (company_id, order_id)
- `ix_purchase_receipts_partner` (company_id, partner_id, receipt_date desc)
- `ix_purchase_receipts_status` (company_id, status, receipt_date desc)

#### `purchase_receipt_lines`

`unit_cost` en moneda base, unidad base, neto de descuento y sin impuestos deducibles (§8.3).

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `receipt_id` | uuid | no |  |  |
| `line_no` | integer | no |  | CHECK line_no > 0 |
| `order_line_id` | uuid | no |  |  |
| `product_id` | uuid | no |  |  |
| `uom_id` | uuid | no |  |  |
| `quantity` | numeric(18,6) | no |  | CHECK quantity > 0 |
| `quantity_base` | numeric(18,6) | no |  | CHECK quantity_base > 0 |
| `unit_cost` | numeric(19,6) | no |  | CHECK unit_cost >= 0 |
| `created_at` | timestamptz | no | `now()` |  |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (receipt_id, line_no)`
- `foreign key (company_id, receipt_id) references purchase_receipts (company_id, id) on delete cascade`
- `foreign key (company_id, order_line_id) references purchase_order_lines (company_id, id) on delete restrict`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict`

Índices:
- `ix_purchase_receipt_lines_receipt` (company_id, receipt_id)
- `ix_purchase_receipt_lines_order_line` (company_id, order_line_id)
- `ix_purchase_receipt_lines_product` (company_id, product_id)

#### `supplier_invoices`

Numeración interna **al confirmar** (serie, ejercicio y número son NULL en borrador; CHECK `(status='draft') = (number is null)`) + `supplier_invoice_number` del proveedor. **Índice único parcial** `(company_id, partner_id, lower(btrim(número)))` sobre `status='confirmed'` ⇒ `DUPLICATE_SUPPLIER_INVOICE` garantizado por la BD (RF-COM-008, R-13); un segundo índice no único acelera el aviso temprano al crear el borrador. Confirmada = inmutable salvo residual/estado de pago y la transición `confirmed → cancelled` (ADR-021.4), que permite el parámetro `allow_cancel` del trigger.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `series_id` | uuid | no |  |  |
| `fiscal_year_id` | uuid | no |  |  |
| `number_seq` | bigint | no |  |  |
| `number` | text | no |  |  |
| `supplier_invoice_number` | text | no |  | CHECK length(btrim(supplier_invoice_number)) > 0 |
| `partner_id` | uuid | no |  |  |
| `invoice_date` | date | no |  |  |
| `due_date` | date | sí |  |  |
| `status` | text | no | `'draft'` | CHECK status in ('draft', 'confirmed', 'cancelled') |
| `payment_status` | text | no | `'pending'` | CHECK payment_status in ('pending', 'partial', 'paid') |
| `amount_residual` | numeric(19,4) | no | `0` | CHECK amount_residual >= 0 |
| `confirmed_at` | timestamptz | sí |  |  |
| `confirmed_by` | uuid | sí |  | FK → users(id) on delete restrict |
| `cancelled_at` | timestamptz | sí |  |  |
| `cancelled_by` | uuid | sí |  | FK → users(id) on delete restrict |
| `cancel_reason` | text | sí |  |  |
| `currency_code` | char(3) | no |  | FK → currencies(code) |
| `exchange_rate` | numeric(19,6) | no | `1` | CHECK exchange_rate > 0 |
| `prices_include_tax` | boolean | no |  |  |
| `payment_term_id` | uuid | sí |  |  |
| `payment_method_id` | uuid | sí |  |  |
| `billing_address_id` | uuid | sí |  |  |
| `delivery_address_id` | uuid | sí |  |  |
| `notes` | text | sí |  |  |
| `internal_notes` | text | sí |  |  |
| `partner_snapshot` | jsonb | sí |  |  |
| `amount_net` | numeric(19,4) | no | `0` |  |
| `amount_tax` | numeric(19,4) | no | `0` |  |
| `amount_total` | numeric(19,4) | no | `0` |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `check (amount_total = amount_net + amount_tax)`
- `unique (company_id, id)`
- `unique (company_id, id, partner_id)`
- `unique (company_id, series_id, number)`
- `unique (company_id, series_id, fiscal_year_id, number_seq)`
- `foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict`
- `foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id) references partners (company_id, id) on delete restrict`
- `foreign key (company_id, payment_term_id) references payment_terms (company_id, id) on delete restrict`
- `foreign key (company_id, payment_method_id) references payment_methods (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id, billing_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `foreign key (company_id, partner_id, delivery_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict`
- `check (status = 'draft' or (partner_snapshot is not null and confirmed_at is not null and due_date is not null))`
- `check ((status = 'cancelled') = (cancelled_at is not null))`
- `check (amount_residual <= amount_total)`
- `check (due_date is null or due_date >= invoice_date)`

Índices:
- `ix_supplier_invoices_dup_check` (company_id, partner_id, lower(btrim(supplier_invoice_number)))
- `ix_supplier_invoices_list` (company_id, invoice_date desc, id desc)
- `ix_supplier_invoices_partner` (company_id, partner_id, invoice_date desc)
- `ix_supplier_invoices_status` (company_id, status, invoice_date desc)
- `ix_supplier_invoices_open` (company_id, partner_id, due_date) where status = 'confirmed' and amount_residual > 0

#### `supplier_invoice_lines`

`order_line_id` y `receipt_line_id` para tres vías y trazabilidad.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `invoice_id` | uuid | no |  |  |
| `order_line_id` | uuid | sí |  |  |
| `receipt_line_id` | uuid | sí |  |  |
| `line_no` | integer | no |  | CHECK line_no > 0 |
| `product_id` | uuid | sí |  |  |
| `description` | text | no |  |  |
| `quantity` | numeric(18,6) | no |  | CHECK quantity > 0 |
| `uom_id` | uuid | no |  |  |
| `unit_price` | numeric(19,6) | no |  | CHECK unit_price >= 0 |
| `discount_pct` | numeric(9,4) | no | `0` | CHECK discount_pct between 0 and 100 |
| `line_net` | numeric(19,4) | no |  |  |
| `created_at` | timestamptz | no | `now()` |  |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, invoice_id, id)`
- `unique (invoice_id, line_no)`
- `foreign key (company_id, invoice_id) references supplier_invoices (company_id, id) on delete cascade`
- `foreign key (company_id, order_line_id) references purchase_order_lines (company_id, id) on delete restrict`
- `foreign key (company_id, receipt_line_id) references purchase_receipt_lines (company_id, id) on delete restrict`
- `foreign key (company_id, product_id) references products (company_id, id) on delete restrict`
- `foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict`

Índices:
- `ix_supplier_invoice_lines_invoice` (company_id, invoice_id)
- `ix_supplier_invoice_lines_order_line` (company_id, order_line_id) where order_line_id is not null
- `ix_supplier_invoice_lines_receipt_line` (company_id, receipt_line_id) where receipt_line_id is not null
- `ix_supplier_invoice_lines_product` (company_id, product_id)

#### `supplier_invoice_line_taxes`

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `invoice_id` | uuid | no |  |  |
| `line_id` | uuid | no |  |  |
| `tax_id` | uuid | no |  |  |
| `tax_scope` | text | no | `'purchase'` | CHECK tax_scope = 'purchase' |
| `tax_name` | text | no |  |  |
| `tax_rate` | numeric(9,4) | no |  |  |

Restricciones de tabla:
- `primary key (line_id, tax_id)`
- `foreign key (company_id, invoice_id, line_id) references supplier_invoice_lines (company_id, invoice_id, id) on delete cascade`
- `foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict`

Índices:
- `ix_supplier_invoice_line_taxes_invoice` (company_id, invoice_id)
- `ix_supplier_invoice_line_taxes_tax` (company_id, tax_id)

#### `supplier_invoice_taxes`

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `company_id` | uuid | no |  |  |
| `invoice_id` | uuid | no |  |  |
| `tax_id` | uuid | no |  |  |
| `tax_scope` | text | no | `'purchase'` | CHECK tax_scope = 'purchase' |
| `tax_name` | text | no |  |  |
| `tax_rate` | numeric(9,4) | no |  |  |
| `base_amount` | numeric(19,4) | no |  |  |
| `tax_amount` | numeric(19,4) | no |  |  |

Restricciones de tabla:
- `primary key (invoice_id, tax_id)`
- `foreign key (company_id, invoice_id) references supplier_invoices (company_id, id) on delete cascade`
- `foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict`

Índices:
- `ix_supplier_invoice_taxes_invoice` (company_id, invoice_id)
- `ix_supplier_invoice_taxes_tax` (company_id, tax_id)

#### `supplier_invoice_installments`

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `invoice_id` | uuid | no |  |  |
| `seq` | smallint | no |  | CHECK seq > 0 |
| `due_date` | date | no |  |  |
| `amount` | numeric(19,4) | no |  | CHECK amount > 0 |
| `amount_residual` | numeric(19,4) | no |  | CHECK amount_residual >= 0 |
| `updated_at` | timestamptz | no | `now()` |  |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (invoice_id, seq)`
- `foreign key (company_id, invoice_id) references supplier_invoices (company_id, id) on delete cascade`
- `check (amount_residual <= amount)`

Índices:
- `ix_supplier_invoice_installments_invoice` (company_id, invoice_id)
- `ix_supplier_invoice_installments_open` (company_id, due_date) where amount_residual > 0

### Tablas de Tesorería mínima (treasury)

#### `payments`

Tesorería mínima (ADR-019). `bank_account_id` queda sin FK hasta F2. Cobro (`inbound`) y pago (`outbound`) comparten tabla y numeración (series `payment_in`/`payment_out`). `UNIQUE (company_id, id, direction, partner_id)` es el destino de la FK desde las asignaciones.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  | FK → companies(id) on delete restrict |
| `series_id` | uuid | no |  |  |
| `fiscal_year_id` | uuid | no |  |  |
| `number_seq` | bigint | no |  |  |
| `number` | text | no |  |  |
| `direction` | text | no |  | CHECK direction in ('inbound', 'outbound') |
| `partner_id` | uuid | no |  |  |
| `payment_date` | date | no |  |  |
| `amount` | numeric(19,4) | no |  | CHECK amount > 0 |
| `currency_code` | char(3) | no |  | FK → currencies(code) |
| `exchange_rate` | numeric(19,6) | no | `1` | CHECK exchange_rate > 0 |
| `payment_method_id` | uuid | no |  |  |
| `reference` | text | sí |  |  |
| `notes` | text | sí |  |  |
| `status` | text | no | `'posted'` | CHECK status in ('posted', 'cancelled') |
| `bank_account_id` | uuid | sí |  |  |
| `cancelled_at` | timestamptz | sí |  |  |
| `cancelled_by` | uuid | sí |  | FK → users(id) on delete restrict |
| `cancel_reason` | text | sí |  |  |
| `created_at, created_by, updated_at, updated_by, version` | timestamptz, uuid, timestamptz, uuid, integer | no* | `now(), –, now(), –, 1` | Columnas comunes R-07; created_by/updated_by FK → users(id); version >= 1 |

Restricciones de tabla:
- `unique (company_id, id)`
- `unique (company_id, id, direction, partner_id)`
- `unique (company_id, series_id, number)`
- `unique (company_id, series_id, fiscal_year_id, number_seq)`
- `foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict`
- `foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict`
- `foreign key (company_id, partner_id) references partners (company_id, id) on delete restrict`
- `foreign key (company_id, payment_method_id) references payment_methods (company_id, id) on delete restrict`
- `check ((status = 'cancelled') = (cancelled_at is not null))`

Índices:
- `ix_payments_list` (company_id, payment_date desc, id desc)
- `ix_payments_partner` (company_id, partner_id, payment_date desc)
- `ix_payments_status` (company_id, direction, status, payment_date desc)

#### `payment_allocations`

Desviación del modelo de arquitectura: en lugar de `(document_type, document_id)` polimórfico hay dos columnas FK nulables (`sales_invoice_id`, `supplier_invoice_id`) con CHECK de exclusividad. Así la BD garantiza integridad referencial real, que la dirección del pago coincide con el tipo de factura (inbound ⇒ venta) y que el tercero del pago es el de la factura (FKs compuestas con `partner_id`). `Σ allocations = amount` y `amount ≤ pendiente` los valida el servicio bajo bloqueo de la factura.

| Columna | Tipo | Null | Default | PK / FK / CHECK |
|---|---|---|---|---|
| `id` | uuid | no | `uuid_v7()` | PK |
| `company_id` | uuid | no |  |  |
| `payment_id` | uuid | no |  |  |
| `direction` | text | no |  | CHECK direction in ('inbound', 'outbound') |
| `partner_id` | uuid | no |  |  |
| `sales_invoice_id` | uuid | sí |  |  |
| `supplier_invoice_id` | uuid | sí |  |  |
| `amount` | numeric(19,4) | no |  | CHECK amount > 0 |
| `created_at` | timestamptz | no | `now()` |  |
| `created_by` | uuid | sí |  | FK → users(id) on delete restrict |

Restricciones de tabla:
- `unique (company_id, id)`
- `foreign key (company_id, payment_id, direction, partner_id) references payments (company_id, id, direction, partner_id) on delete restrict`
- `foreign key (company_id, sales_invoice_id, partner_id) references sales_invoices (company_id, id, partner_id) on delete restrict`
- `foreign key (company_id, supplier_invoice_id, partner_id) references supplier_invoices (company_id, id, partner_id) on delete restrict`
- `check ((direction = 'inbound' and sales_invoice_id is not null and supplier_invoice_id is null) or (direction = 'outbound' and supplier_invoice_id is not null and sales_invoice_id is null))`

Índices:
- `ix_payment_allocations_payment` (company_id, payment_id)
- `ix_payment_allocations_sales` (company_id, sales_invoice_id) where sales_invoice_id is not null
- `ix_payment_allocations_supplier` (company_id, supplier_invoice_id) where supplier_invoice_id is not null
- `ux_payment_allocations_sales` (único) (payment_id, sales_invoice_id) where sales_invoice_id is not null
- `ux_payment_allocations_supplier` (único) (payment_id, supplier_invoice_id) where supplier_invoice_id is not null

## 5. Funciones, triggers y vistas

| Objeto | Tipo | Qué hace | Regla |
|---|---|---|---|
| `uuid_v7()` | función | UUIDv7 de respaldo | R-01 |
| `fn_touch_updated_at()` | trigger BEFORE UPDATE (38 tablas) | `updated_at = now()` si la fila cambia | R-07 |
| `fn_forbid_mutation()` | trigger | Bloquea UPDATE/DELETE/TRUNCATE en `stock_moves` y `audit_log` (padre y particiones) y TRUNCATE en `domain_events` (`ERP10`) | R-09 |
| `fn_audit_create_partition(mes)` / `fn_audit_ensure_partitions(n)` | funciones (solo `erp_owner`) | Crean la partición mensual de `audit_log` (idempotente) y garantizan mes actual + `n` siguientes | RC-11 |
| `fn_audit_harden_partition(regclass)` | función (solo `erp_owner`) | Trigger `TRUNCATE` + `REVOKE` a `erp_app` en una partición | R-09 |
| `fn_audit_detach_old_partitions(meses)` | función (solo `erp_owner`) | Separa (`DETACH`, sin borrar) las particiones más antiguas que `meses` (mínimo 12) y devuelve sus nombres | RC-11 |
| `fn_domain_events_guard()` | trigger | Solo se pueden modificar columnas de procesamiento; DELETE prohibido | R-09 |
| `fn_invoice_header_guard(modo)` | trigger | Cabecera de factura no borrador = inmutable (salvo residual/estado de cobro y, en proveedor, anulación) (`ERP11`) | R-09 |
| `fn_child_guard(padre, fk, modo)` | trigger | Hijos de un documento que ya no es borrador: INSERT/UPDATE/DELETE prohibidos (vencimientos: solo `amount_residual`). Se aplica a líneas, impuestos y vencimientos de facturas y a líneas de albaranes/recepciones validados | R-09 |
| `fn_no_delete_numbered()` | trigger | Un documento con `number` no se borra (`ERP12`) | R-08 |
| `fn_check_stock_move()` | trigger | Solo productos `storable` admiten movimientos (`ERP32`) | ADR-011 |
| `fn_check_stock_level()` | trigger | Saldo negativo solo si el almacén lo permite (`ERP03`) | RF-INV-012 |
| `fn_partner_tax_flag()` / `fn_settings_tax_mode()` | triggers | Normalizan el NIF y mantienen el flag de unicidad | R-14 |
| `fn_next_document_number(...)` | función de negocio | Numeración sin saltos con bloqueo de fila (`ERP20` serie, `ERP21` ejercicio, `ERP22` fecha) | ADR-010 |
| `fn_record_stock_move(...)` | función de negocio | Movimiento + saldo + coste medio en una transacción (`ERP30` cantidad, `ERP31` producto) | ADR-011 |
| `v_stock_integrity`, `v_cost_integrity`, `v_reservation_integrity` | vistas | Discrepancias entre saldos/costes/reservas y sus fuentes; deben estar vacías | RF-INV-004 |

Las dos funciones de negocio son implementación de referencia y banco de pruebas (la semilla las usa para generar datos coherentes). La app **puede** llamarlas desde SQLAlchemy o reimplementarlas en Python con las mismas consultas (§6); lo importante es que la semántica sea una sola. Si se reimplementan, los tests de integración deben comparar ambas.

Códigos de error propios (`SQLSTATE`): `ERP03` stock insuficiente, `ERP10` tabla append-only, `ERP11` documento no editable, `ERP12` documento numerado no borrable, `ERP20/21/22` numeración, `ERP30/31/32` stock. El backend los traduce a `409 INSUFFICIENT_STOCK`, `409 INVALID_STATE_TRANSITION`, `409 NO_FISCAL_YEAR`, `409 DATE_BEFORE_LAST_INVOICE`... Son la **red de seguridad**; el servicio valida antes y devuelve el error con detalle por línea.

## 6. Consultas críticas e índices que las sirven

> Los planes de ejecución **no se han medido** (no había PostgreSQL disponible). Debajo se indica el índice previsto y el plan esperado; hay que verificarlo con `EXPLAIN (ANALYZE, BUFFERS)` sobre datos sintéticos de volumen S-05 antes de cerrar el MVP (tarea pendiente, §13).

### 6.1 Stock actual (por almacén, producto, disponible)

```sql
-- Saldo materializado: lectura puntual o por almacén
select l.product_id, l.warehouse_id, l.qty_on_hand, l.qty_reserved,
       l.qty_on_hand - l.qty_reserved as available
  from stock_levels l
 where l.company_id = :company and l.warehouse_id = :wh;      -- ix_stock_levels_warehouse
-- por producto y almacén: PK (company_id, product_id, warehouse_id)

-- Pendiente de recibir (se calcula, no se guarda)
select l.product_id, sum(l.quantity - l.qty_received) as incoming
  from purchase_order_lines l
  join purchase_orders o on o.company_id = l.company_id and o.id = l.order_id
 where o.company_id = :company and o.status in ('confirmed', 'received_partial')   -- ix_purchase_orders_incoming
 group by l.product_id;                                                            -- ix_purchase_order_lines_order

-- Comprobación de integridad (nocturna): el stock ES la suma de los movimientos
select * from v_stock_integrity where company_id = :company;       -- debe devolver 0 filas
```
Índice de la comprobación: recorre `stock_moves` con `ix_stock_moves_kardex` agrupando por `(product_id, warehouse_id)`. Es un barrido completo del movimiento de la empresa (aceptable en un job nocturno; no se usa en pantalla).

### 6.2 Kardex (historial con saldo acumulado y paginación por cursor)

```sql
-- Saldo inicial antes de la página (no se arrastra todo el histórico en cada petición)
select coalesce(sum(quantity * direction), 0) as opening_qty, coalesce(sum(total_value * direction), 0) as opening_value
  from stock_moves
 where company_id = :company and product_id = :product and warehouse_id = :wh
   and (move_date, seq) < (:cursor_date, :cursor_seq);

-- Página (keyset): ordenada por (move_date, seq), con saldo acumulado
select m.*, sum(m.quantity * m.direction) over (order by m.move_date, m.seq) as running_qty
  from stock_moves m
 where m.company_id = :company and m.product_id = :product and m.warehouse_id = :wh
   and (m.move_date, m.seq) > (:cursor_date, :cursor_seq)
 order by m.move_date, m.seq
 limit 100;
```
Índice: `ix_stock_moves_kardex (company_id, product_id, warehouse_id, move_date, seq)` ordena directamente (sin `Sort`). Sin `warehouse_id` (todos los almacenes) usa el prefijo `(company_id, product_id)` y ordena en memoria las filas de un producto (miles como máximo). `avg_cost_after` ya viene en la fila (no hay que recalcular). En el kardex por almacén, el saldo en valor se obtiene de `total_value * direction` acumulado; el coste medio mostrado es el de la empresa (SA-10).

### 6.3 Coste medio al recibir (dentro de la transacción de validar la recepción)

```sql
-- 1) bloqueo ordenado por product_id (evita interbloqueos entre recepciones concurrentes)
select avg_cost, qty_total from product_costs
 where company_id = :company and product_id = :p for update;                  -- PK
select 1 from stock_levels
 where company_id = :company and product_id = :p and warehouse_id = :wh for update;  -- PK

-- 2) nuevo coste (entrada de q unidades a coste c)
--    qty_total > 0:  avg' = round((qty_total*avg + q*c) / (qty_total + q), 6)
--    qty_total <= 0: avg' = c
-- 3) insert into stock_moves (...avg_cost_after = avg'...);
--    update product_costs set avg_cost = avg', qty_total = qty_total + q;
--    update stock_levels  set qty_on_hand = qty_on_hand + q;                 -- trigger de saldo negativo
```
Índice: solo las PKs de `product_costs` y `stock_levels`. Las salidas se valoran al `avg_cost` vigente (no lo cambian) y las transferencias (`transfer_in/out`) no tocan `product_costs`. Ejemplo comprobable en la semilla: 12 portátiles a 520, salen 5, entran 10 a 535 ⇒ `(7·520 + 10·535) / 17 = 528,823529`.

### 6.4 Reserva de número (numeración sin saltos)

```sql
insert into document_sequences (company_id, series_id, fiscal_year_id)
values (:company, :series, :fy) on conflict (series_id, fiscal_year_id) do nothing;

select next_number, last_document_date from document_sequences
 where series_id = :series and fiscal_year_id = :fy for update;                 -- PK (series_id, fiscal_year_id)
-- ... comprobar fecha >= last_document_date (facturas) ...
update document_sequences set next_number = next_number + 1,
       last_document_date = greatest(coalesce(last_document_date, :d), :d)
 where series_id = :series and fiscal_year_id = :fy;
-- número = prefijo || '-' || año || '-' || lpad(next_number, padding, '0')
```
Índice: la PK `(series_id, fiscal_year_id)`. El `FOR UPDATE` serializa las confirmaciones de una misma serie y ejercicio (≈ 1 por transacción, milisegundos) y es el único punto de contención asumido (ADR-010). Si la transacción falla, la fila vuelve a su valor: sin huecos. Con el pooler de Neon (PgBouncer en modo transacción) funciona porque el bloqueo vive dentro de una sola transacción.

### 6.5 Aging de cobros (cuentas por cobrar por tramos)

```sql
select p.code, p.name,
       sum(i.amount_residual) filter (where :today - i.due_date <= 0)             as not_due,
       sum(i.amount_residual) filter (where :today - i.due_date between 1 and 30)  as d1_30,
       sum(i.amount_residual) filter (where :today - i.due_date between 31 and 60) as d31_60,
       sum(i.amount_residual) filter (where :today - i.due_date > 60)              as d60_plus,
       sum(i.amount_residual)                                                      as total
  from sales_invoice_installments i
  join sales_invoices f on f.company_id = i.company_id and f.id = i.invoice_id and f.status = 'confirmed'
  join partners p       on p.company_id = f.company_id and p.id = f.partner_id
 where i.company_id = :company and i.amount_residual > 0                      -- ix_sales_invoice_installments_open
 group by p.code, p.name order by p.code;
```
Índice: `ix_sales_invoice_installments_open (company_id, due_date) WHERE amount_residual > 0`. Es **parcial**: contiene solo lo pendiente, que es una fracción pequeña de los vencimientos históricos, y por eso es pequeño y rápido. Misma forma para proveedores con `supplier_invoice_installments`. KPI "facturas vencidas por cobrar" (`overdue_receivables`): misma consulta con `i.due_date < :today` y `sum(i.amount_residual)`. `payment_status = 'overdue'` en los filtros del listado equivale a `exists (vencimiento con residual > 0 y due_date < hoy)` y se apoya en el mismo índice.

### 6.6 Listados paginados y búsquedas

```sql
-- Listado de facturas (offset ≤ 100 por página; keyset para exportaciones y tablas grandes)
select id, number, invoice_date, partner_id, amount_total, amount_residual, payment_status
  from sales_invoices
 where company_id = :company and (invoice_date, id) < (:last_date, :last_id)
 order by invoice_date desc, id desc limit 50;                                -- ix_sales_invoices_list
-- filtros: por cliente → ix_sales_invoices_partner; por estado → ix_sales_invoices_status;
-- abiertas por tercero → ix_sales_invoices_open (parcial)

-- Búsqueda q de terceros/productos (R-12)
select id, code, name from partners
 where company_id = :company and (name ilike '%' || :q || '%' or code ilike '%' || :q || '%')
 order by name limit 25;                                                      -- ix_partners_name_trgm / _code_trgm (BitmapOr)
```
`ix_partners_name_trgm` y análogos son GIN **sin** `company_id` (haría falta `btree_gin`): con 1-2 empresas el filtro posterior por `company_id` es barato. Si el número de empresas crece, se añade `btree_gin` y se reconstruyen como `(company_id, name gin_trgm_ops)`. Es una decisión de coste/beneficio consciente.

## 7. Fases 2-4: tablas y columnas clave

Todas son **expansión pura** (tablas nuevas o columnas nullable), por lo que cada fase se entrega con migraciones Alembic sin tocar datos del MVP. Convenciones idénticas (R-01..R-14): `company_id`, UUIDv7, FKs compuestas, columnas comunes.

### 7.1 Núcleo y maestros (F2-F4)

| Tabla | Fase | Columnas clave | Relación / nota |
|---|---|---|---|
| `attachments` | 2 | `entity_type, entity_id, file_name, mime_type, size_bytes, storage_key, sha256, uploaded_by` | Binario en almacén de objetos; polimórfica |
| `approval_requests` | 2 | `document_type, document_id, rule_code, requested_by, approver_id, status (pending/approved/rejected), decided_at, comment` | Aprobaciones genéricas (límite de crédito, OC por importe) |
| `notifications` | 3 | `user_id, type, payload jsonb, read_at` | |
| `pricelists`, `pricelist_items` | 2 | `name, currency_code, valid_from/to`; item: `pricelist_id, product_id\|category_id, min_qty, price` | `partners.pricelist_id` (columna nullable nueva) |
| `product_suppliers` | 2 | `product_id, partner_id, supplier_sku, price, lead_time_days, min_qty` | Alimenta OC desde stock bajo mínimo |
| `product_attributes`, `product_variants` | 4 | atributos y combinaciones; `products.template_id` | |

### 7.2 Inventario (F2-F4)

| Tabla | Fase | Columnas clave |
|---|---|---|
| `locations` | 2 | `warehouse_id, parent_id, code, path, is_active` (jerárquica); `stock_levels` y `stock_moves` ganan `location_id` nullable |
| `stock_transfers`, `stock_transfer_lines` | 2 | `number, from_warehouse_id, to_warehouse_id, status (draft/in_transit/received), product_id, quantity, qty_received`; genera `transfer_out` y `transfer_in` (el coste medio no cambia) |
| `reorder_rules` | 2 | `product_id, warehouse_id, min_qty, max_qty, lead_time_days` |
| `physical_counts`, `physical_count_lines` | 3 | `warehouse_id, status, product_id, theoretical_qty, counted_qty`; genera `inventory_adjustments` |
| `lots`, `serial_numbers` | 4 | `product_id, code, expiry_date`; `stock_moves.lot_id/serial_id` |

### 7.3 Ventas y compras (F2)

| Tabla | Columnas clave |
|---|---|
| `sales_returns`, `sales_return_lines` | `number, delivery_id, invoice_id, status, restock bool`; genera `customer_return_in` al coste del movimiento de salida original y una nota de crédito |
| `purchase_requests`, `purchase_request_lines` | `number, requested_by, reason, status (draft/pending_approval/approved/rejected)` |
| `supplier_returns`, `supplier_return_lines` | genera `supplier_return_out` y nota de crédito de proveedor |
| Columnas nuevas | `sales_*.discount_pct_global`, `payments`/documentos en moneda ≠ base (el esquema ya guarda `currency_code`/`exchange_rate`); tolerancias de tres vías en `company_settings` |

### 7.4 Contabilidad (F2)

```mermaid
erDiagram
  account_templates ||--o{ account_template_lines : plantilla
  accounts ||--o{ accounts : parent_id
  fiscal_years ||--o{ fiscal_periods : "mensuales"
  journals ||--o{ journal_entries : diario
  journal_entries ||--o{ journal_entry_lines : apuntes
  accounts ||--o{ journal_entry_lines : cuenta
  fiscal_periods ||--o{ journal_entries : periodo
  accounts ||--o{ account_mappings : "cuentas por defecto"
  accounts ||--o{ taxes : "ledger_account_id (sustituye ledger_account_code)"
  domain_events ||--o{ journal_entries : "source_event_id"
```

| Tabla | Columnas clave y restricciones |
|---|---|
| `account_templates`, `account_template_lines` | Plantillas globales (PGC PYMES, genérica): `code, name, type, parent_code` |
| `accounts` | `code` (único por empresa), `name`, `type` (asset/liability/equity/income/expense), `parent_id`, `is_postable`, `is_active` |
| `fiscal_periods` | `fiscal_year_id, number, start_date, end_date, status (open/closed)`; `EXCLUDE` de solapes igual que `fiscal_years`; el cierre bloquea apuntes (RF-CON-015) |
| `journals` | `code, name, type (sales/purchases/bank/general/opening)`; serie propia de numeración |
| `journal_entries` | `number, journal_id, period_id, entry_date, status (draft/posted), source_type, source_id, source_event_id, reversal_of_id, total_debit, total_credit`; `CHECK (total_debit = total_credit)`; inmutable una vez `posted` (mismo patrón de trigger que facturas) |
| `journal_entry_lines` | `entry_id, line_no, account_id, partner_id, description, debit, credit`; `CHECK (debit >= 0 AND credit >= 0 AND (debit = 0 OR credit = 0))` |
| `account_mappings` | `scope (company/category/product/partner), scope_id, purpose (sales/purchases/vat_out/vat_in/receivable/payable/inventory/cogs), account_id` |
| Cambios al MVP | `taxes.ledger_account_id` (nullable → FK a `accounts`; migración expandir-migrar-contraer desde `ledger_account_code`); `domain_events.accounting_status` ya existe; comando de backfill sobre el índice parcial `ix_domain_events_pending` |

### 7.5 Tesorería ampliada (F2)

| Tabla | Columnas clave |
|---|---|
| `bank_accounts` | `name, iban, currency_code, ledger_account_id, is_active`. `payments.bank_account_id` pasa a FK compuesta (la columna ya existe) |
| `bank_statements`, `bank_statement_lines` | `account_id, period, opening/closing_balance`; línea: `date, amount, description, reference, status (unmatched/matched)`; mapeo CSV guardado por cuenta |
| `reconciliations` | `statement_line_id, payment_id, amount`; unicidad para no conciliar dos veces la misma línea |
| Anticipos | `payment_allocations` admite pagos sin asignar completa (`payments.is_advance`) y asignación posterior |

### 7.6 RRHH (F3)

| Tabla | Columnas clave |
|---|---|
| `departments` | `name, parent_id, manager_employee_id` |
| `employees` | `code, first_name, last_name, user_id (nullable, único por empresa), department_id, manager_id, position, hire_date, termination_date, status`. Datos sensibles (DNI, IBAN, salario) en `employee_sensitive` (1:1, permiso propio, enmascarados en auditoría) |
| `absence_types`, `absence_allocations`, `absence_requests` | `days_per_year`; solicitud: `employee_id, type_id, from_date, to_date, days, status (draft/pending/approved/rejected)` |
| `payroll_concepts`, `payslips`, `payslip_lines` | `period, employee_id, gross, net, status`; línea: `concept_id, amount` (CHECK de cuadre) |

### 7.7 CRM y proyectos (F3-F4)

| Tabla | Fase | Columnas clave |
|---|---|---|
| `pipeline_stages` | 3 | `name, sequence, probability, is_won, is_lost` |
| `leads` | 3 | `name, contact, email, source, status, owner_id, converted_partner_id` |
| `opportunities` | 3 | `partner_id\|lead_id, stage_id, expected_amount, expected_close_date, owner_id, quote_id` (FK a `sales_quotes`) |
| `activities` | 3 | polimórfica: `entity_type, entity_id, type, due_at, done_at, assigned_to` |
| `projects`, `tasks` | 4 | `code, name, partner_id, status, budget_hours`; tarea: `project_id, assignee_employee_id, estimate_hours, status` |
| `timesheets` | 4 | `employee_id, task_id, work_date, hours (CHECK 0 < h <= 24), billable, sales_invoice_line_id` |

## 8. Seguridad de datos

- **Roles**: `erp_owner` (propietario, solo para migraciones, vía `DATABASE_URL_DIRECT`) y `erp_app` (la aplicación, vía pooler). `erp_app` no es superusuario ni propietario, no tiene `TRUNCATE`, `DROP` ni DDL, y en `stock_moves`/`audit_log` (y todas sus particiones)/`domain_events` solo `SELECT/INSERT` (+ `UPDATE` por columnas en eventos). Las funciones de gestión de particiones tienen `EXECUTE` revocado a `PUBLIC`: solo `erp_owner`. Los `GRANT` están en `schema.sql`; en Neon el rol `erp_app` se crea desde la consola o API y se le asigna contraseña allí (el script no guarda ninguna).
- **Aislamiento entre empresas**: capas 2-3 de §7.3 (filtro ORM + FKs compuestas). RLS de PostgreSQL queda para F2 (PD-01): el esquema ya lo permite sin cambios (`company_id` en todas las tablas); con el pooler en modo transacción hay que usar `SET LOCAL app.company_id` dentro de la transacción.
- **Datos personales** (RGPD básico, ADR-023): `partners`, `partner_contacts`, `users`. Nada de PII en `audit_log.changes` más allá de los cambios de campos de negocio; los secretos (`password_hash`, tokens) están excluidos de la auditoría por la capa de aplicación.
- **Semilla**: solo datos ficticios (`*.example`, `*.erp.local`, CIF/IBAN inventados) y **hashes de contraseña inválidos a propósito**: no existe ninguna contraseña que los verifique. Hay que fijar la contraseña con el comando de administración del backend.
- **Pooler de Neon (PgBouncer, modo transacción)**: sin sentencias preparadas del lado servidor (`prepare_threshold=None`), `SET LOCAL` en vez de `SET`, y las migraciones por la conexión directa. Los `FOR UPDATE` de numeración y stock funcionan porque viven dentro de una sola transacción.

## 9. Migraciones con Alembic

`db/schema.sql` es la **revisión 0001 de referencia**. Plan:

1. Los modelos SQLAlchemy reproducen las tablas; `alembic revision --autogenerate` genera la mayor parte. Se revisa el SQL (no se confía a ciegas en el autogenerate) y se completa con `op.execute(...)` para lo que Alembic no modela: extensiones, `uuid_v7()`, `EXCLUDE USING gist`, columnas generadas, índices parciales/trigram, triggers, vistas, `GRANT`.
2. En CI: aplicar `alembic upgrade head` en una BD vacía y comparar `pg_dump --schema-only` con el de `schema.sql` (cualquier diferencia rompe el build). Después `alembic downgrade base` y de nuevo `upgrade head`.
3. Cada fase posterior es una migración de **expansión**; los cambios con datos usan expandir → migrar por lotes → contraer. En tablas grandes (`audit_log`, `stock_moves`) los índices nuevos se crean con `CREATE INDEX CONCURRENTLY` (fuera de transacción: `op.get_context().autocommit_block()`).
4. Una migración ya aplicada en otro entorno no se edita: se añade otra.
5. El `downgrade` de la 0001 elimina todo (solo permitido en local/CI; en Neon nunca sin confirmación explícita).

## 10. Estimación de tamaño frente al 1 GB de Neon Free

Cálculo analítico (no medido). Hipótesis por fila incluyendo cabecera de tupla (24 B) y sus índices:

| Concepto | Tamaño estimado |
|---|---|
| Factura de venta (cabecera con `jsonb` de instantánea y 7 índices) | ≈ 900 B |
| Línea de documento (≈ 150 B + 3-4 índices) | ≈ 450 B |
| Impuesto por línea / desglose / vencimiento | ≈ 200 / 150 / 200 B |
| **Documento comercial típico (4 líneas)** | **≈ 3,5 KB** |
| Movimiento de stock (fila + 5 índices) | ≈ 450 B |
| Entrada de `audit_log` (≈ 380 B + 4 índices) | ≈ 570 B; unas 8 por documento ⇒ **≈ 4,5 KB por documento** |
| Producto (con 2 índices trigram) | ≈ 1 KB; tercero ≈ 1,2 KB (con direcciones/contactos) |

| Escenario | Documentos/año | Documentos | Auditoría | Movimientos | Maestros | **Total/año** | Años hasta 1 GB (con 25 % de margen para bloat/WAL) |
|---|---|---|---|---|---|---|---|
| Demo / uso ligero (5.000 productos) | 2.000 | 7 MB | 9 MB | 1,5 MB | 7 MB | **≈ 25 MB** | > 25 |
| Pyme pequeña | 20.000 | 70 MB | 90 MB | 14 MB | 55 MB (50.000 productos) | **≈ 230 MB** | ≈ 3 |
| Volumen S-05 completo (200.000 documentos/año/empresa) | 200.000 | 700 MB | 900 MB | 135 MB | 55 MB | **≈ 1,8 GB** | **< 5 meses** |

Las cifras de auditoría de la tabla anterior son **por año**; con la retención de 12 meses de RC-11 (§10.1) la auditoría deja de crecer sin límite: se estabiliza en torno a un año de datos (+ hasta 1 mes extra mientras se exporta).

Conclusiones (coherentes con RK-01):
- **La auditoría pesa más que los propios documentos.** Es lo primero a vigilar. Palancas: (1) auditar líneas con un solo registro por documento (`changes` agregado) en vez de uno por línea (≈ −40 %); (2) **particionar `audit_log` por mes y conservar 12 meses en la BD** (implementado, §10.1; decisión del usuario RC-11); (3) no auditar lecturas.
- **Efecto de la retención de 12 meses** (cálculo, no medido; con el 25 % de margen para bloat/WAL, techo útil ≈ 768 MB y auditoría en régimen estable de 12-13 meses):
  - Demo: auditoría ≈ 9-10 MB constante; el resto crece ≈ 16 MB/año: sigue habiendo > 25 años.
  - Pyme pequeña: auditoría estable ≈ 90-98 MB; el resto crece ≈ 140 MB/año ⇒ **≈ 4,8 años hasta 1 GB** (antes ≈ 3).
  - Volumen S-05: la auditoría sola ocupa ≈ 900-975 MB en régimen estable y **sigue sin caber** en Neon Free (con `changes` agregado, ≈ 540-585 MB, aún sin sitio para el resto). La retención de 12 meses no resuelve S-05; solo evita que el problema sea acumulativo. S-05 exige el plan B de ADR-017 (local o VM Always Free).
  - Los 5 años de retención del requisito original pasan a **almacenamiento en frío** (§10.1), no a la BD.
- Con volumen S-05 Neon Free no sirve más de unos meses: plan B de ADR-017 (local o VM Always Free).
- El KPI `GET /admin/system-status` debe leer `pg_database_size(current_database())` y avisar al 70 % y 85 %. Para medir de verdad: cargar el generador sintético y ejecutar

```sql
select relname, pg_size_pretty(pg_total_relation_size(c.oid)) as total,
       pg_size_pretty(pg_relation_size(c.oid)) as heap
  from pg_class c join pg_namespace n on n.oid = c.relnamespace
 where n.nspname = 'public' and c.relkind = 'r'
 order by pg_total_relation_size(c.oid) desc limit 15;
```
- Los índices de tabla `ix_*_open` y `ix_*_pending` son parciales para no pagar espacio por filas cerradas.

### 10.1 Retención y particionado de `audit_log` (RC-11)

**Decisión del usuario**: 12 meses de auditoría en la BD; lo anterior se exporta comprimido a almacenamiento gratuito.

**Por qué particiones mensuales y no anuales.** El usuario propuso particiones anuales; con una partición por año, "12 meses en la BD" no se puede cumplir: solo se puede borrar un año entero, de modo que la BD contendría entre 12 y 24 meses (hasta 2× el tamaño de la auditoría, que es lo que se quiere acotar frente a 1 GB). Con particiones mensuales: retención exacta (12 meses completos + el mes en curso), exportaciones pequeñas (≈ 1/12 del año; unos pocos MB comprimidos en la pyme pequeña, lo que cabe en un artifact), 13-16 particiones vivas (coste de planificación despreciable) y un trabajo mensual sencillo. **Decisión a ratificar** (si el usuario prefiere anuales, solo cambian los límites y el nombre en `fn_audit_create_partition`).

**Estructura.** `audit_log` `PARTITION BY RANGE (occurred_at)`, límites en UTC (`2026-12-01 00:00:00+00` a `2027-01-01 00:00:00+00`), PK `(id, occurred_at)`, particiones `audit_log_YYYY_MM` y `audit_log_default`. Particiones iniciales en `schema.sql`: de `2026_10` (la semilla audita en oct/nov-2026) hasta 3 meses después del mes actual. La partición por defecto existe para que **auditar nunca falle** por falta de partición; debe estar siempre vacía (`checks.sql` lo comprueba y el job mensual debe avisar si no). Si tuviera filas, hay que crear la partición que falte, lo que fallará mientras existan filas en la por defecto que le correspondan: moverlas antes (`DELETE`/`INSERT` por `erp_owner`, deshabilitando temporalmente el trigger solo en ese caso y dejando constancia).

**Creación de las siguientes (job mensual, gratuito).** Un workflow de GitHub Actions con `schedule` (día 1 de cada mes, 02:00 UTC; mismo mecanismo que el backup diario de §11) conecta con `DATABASE_URL_DIRECT` como `erp_owner` y ejecuta `select fn_audit_ensure_partitions(3);` (idempotente: crea mes actual + 3). Margen de 3 meses para que un fallo del job no pare nada. Alternativa local/VM: `cron` o `pg_cron` si la extensión está disponible (no hay que depender de ella). Alembic: la migración inicial crea la tabla, y las particiones no se versionan por migración (las gestiona el job).

**Exportación y eliminación de la partición antigua** (mismo job, tras crear las nuevas; solo `erp_owner`, nunca `erp_app`):

```bash
# 1) Listar candidatas (más antiguas que 12 meses completos); no cambia nada
psql "$DATABASE_URL_DIRECT" -Atc "select c.relname from pg_inherits i join pg_class c on c.oid=i.inhrelid
  where i.inhparent='audit_log'::regclass and c.relname ~ '^audit_log_[0-9]{4}_[0-9]{2}$' order by 1"

# 2) Exportar la partición (ej. audit_log_2025_11), comprimir y cifrar (contiene IP y datos de negocio)
pg_dump --data-only --format=custom --compress=9 --table=audit_log_2025_11 "$DATABASE_URL_DIRECT" \
  | age -r "$BACKUP_AGE_PUBLIC_KEY" > audit_log_2025_11.dump.age
#    alternativa legible: \copy (select * from audit_log_2025_11) to program 'gzip > audit_log_2025_11.csv.gz' csv header
sha256sum audit_log_2025_11.dump.age > audit_log_2025_11.dump.age.sha256

# 3) Subir a almacenamiento gratuito y VERIFICAR la subida (descargar y comparar sha256) antes de seguir
#    - artifact de GitHub Actions (actions/upload-artifact), o mejor un asset de GitHub Release en un
#      repositorio privado
# 4) Separar la partición del padre (rápido, sin borrar datos) y, con la exportación verificada, eliminarla
psql "$DATABASE_URL_DIRECT" -c "select fn_audit_detach_old_partitions(12)"   # devuelve los nombres separados
psql "$DATABASE_URL_DIRECT" -c "drop table audit_log_2025_11"                # irreversible: solo tras verificar
```

Notas importantes:
- **Artifacts de GitHub no son almacenamiento permanente**: caducan (retención configurable, 90 días como máximo en repos públicos y privados; verificar la cuota y el máximo vigentes de la cuenta gratuita). Para conservar 5 años hay que guardar copia en algo sin caducidad también gratuito: asset de GitHub Release en repositorio privado (sin caducidad; verificar límites vigentes) o disco local/NAS del usuario. Se recomienda ambos.
- El `DROP` (paso 4) es destructivo e irreversible: el job debe **abortar** si falta el `.sha256` o la verificación de subida falla. Cualquier `DROP` manual requiere confirmación explícita del usuario.
- **Quién**: solo `erp_owner` (conexión directa). `erp_app` no es propietario, no puede `DETACH`/`DROP` ni ejecutar las funciones (`EXECUTE` revocado a `PUBLIC`). Los triggers de inmutabilidad no impiden el `DROP` de una partición: es la vía legítima y auditada de purga; por eso el workflow de purga debe ser el único con acceso al secreto `DATABASE_URL_DIRECT`.
- Restaurar para una consulta puntual: descifrar, `pg_restore` a una tabla suelta en una BD aparte (no reincorporar a `audit_log`).
- Espacio: `DROP` de una partición devuelve el espacio de inmediato al sistema (a diferencia de `DELETE`, que deja bloat), que es la otra ventaja del particionado.

## 11. Estrategia de backups y restauración

(Los límites del plan gratuito se **verificarán al desplegar**: pueden cambiar; cifras de `02-arquitectura.md` §11.2.)

| Capa | Mecanismo | RPO | Notas |
|---|---|---|---|
| Copia lógica diaria (principal) | GitHub Actions 03:00 UTC: `pg_dump --format=custom --no-owner` contra `DATABASE_URL_DIRECT` (conexión directa, no el pooler), cifrado con `age`, artifact con retención de 14 días (o Backblaze B2 con ciclo de vida) | 24 h | RNF-BCK-001/004. `pg_dump` 17 o superior. Con 25-250 MB el dump comprime ≈ 4:1 |
| Historial de Neon | Restauración a un punto reciente dentro de la ventana del plan gratuito (≈ 6 h según el documento de arquitectura) | minutos | Red de seguridad, no sustituye la copia lógica |
| Local (Docker) | `pg_dump` manual o `docker compose exec postgres pg_dump ...` | a demanda | El volumen `erp_pgdata` no es una copia de seguridad |

Comandos (sin credenciales; las URLs vienen de variables de entorno / secretos de GitHub):

```bash
# Backup
pg_dump --format=custom --no-owner --dbname "$DATABASE_URL_DIRECT" \
  | age -r "$BACKUP_AGE_PUBLIC_KEY" > "erp-$(date -u +%F).dump.age"

# Restauración en una BD vacía (rama nueva de Neon o Docker local)
age -d -i "$AGE_KEY_FILE" erp-2026-12-08.dump.age > erp.dump
psql "$TARGET_ADMIN_URL" -c "create database erp_restore"
psql "$TARGET_ADMIN_URL/erp_restore" -c "do \$\$ begin if not exists (select 1 from pg_roles where rolname='erp_app') then create role erp_app nologin; end if; end \$\$"
pg_restore --no-owner --role=erp_owner --dbname "$TARGET_ADMIN_URL/erp_restore" erp.dump
```
Validación posterior (criterio de salida del MVP, RNF-BCK-002): `select count(*) from v_stock_integrity` = 0 (y las otras dos vistas), recuento por tabla frente al origen, `select max(number_seq)` por serie sin huecos, y `psql -f db/checks.sql` contra la copia. RTO objetivo 4 h (depende de que haya una persona disponible). Ensayo de restauración obligatorio antes de la primera versión usable. Recordatorio: el dump contiene datos personales; se cifra siempre y no se sube a repositorios.

## 12. Incoherencias detectadas

Prevalece `04-decisiones.md`; donde las decisiones no dicen nada, se ha seguido el contrato de `03-api.md` (que es lo que consume el frontend) y se anota aquí.

| # | Incoherencia | Resolución adoptada |
|---|---|---|
| 1 | `02` §5.2 define `PaymentAllocation` con `document_type + document_id` (polimórfico) y `02` §3.3 dice que `treasury` **no depende** de ventas/compras. Un polimórfico no admite FKs, pero las FKs reales dan integridad y coherencia de dirección/tercero. | Dos FKs nulables (`sales_invoice_id`, `supplier_invoice_id`) con `CHECK` de exclusividad y FKs compuestas que fijan dirección y tercero. El acoplamiento es solo a nivel de tabla (en SQLAlchemy basta `ForeignKey("sales_invoices.id")` por nombre, sin importar los modelos de `sales`); el código de `treasury` sigue sin importar `sales`. **Decisión a ratificar.** |
| 2 | `R-09` dice que las facturas confirmadas son inmutables salvo `amount_residual`/`payment_status`, pero `ADR-021.4` y `02` §8.4 permiten **anular** una factura de proveedor confirmada. | `fn_invoice_header_guard('allow_cancel')` permite la transición `confirmed → cancelled` (con `cancelled_at/by/reason`) solo en `supplier_invoices`. Las ventas son estrictamente inmutables (se corrige con rectificativa). |
| 3 | `02` §5.2 llama `fiscal` al tipo de dirección; `03` (`PartnerIn.addresses`) usa `billing`/`delivery`. | `partner_addresses.type IN ('billing','delivery')` (contrato de la API). |
| 4 | `02` §5.2 lista los métodos de pago como "efectivo, transferencia, tarjeta, pagaré"; `03` §2.6 define `kind: cash\|transfer\|card\|promissory_note\|other`. | CHECK con los valores de la API. |
| 5 | `R-01` pide UUIDv7 generado por el backend, pero PostgreSQL 17 no tiene `uuidv7()`. | Función `uuid_v7()` como `DEFAULT` de respaldo; el backend sigue generando el UUID. |
| 6 | `R-02` exige `company_id NOT NULL` en toda tabla de negocio, pero `02` §8.1 audita `login`/`login_failed`, que ocurren antes de elegir empresa; `jobs` también puede ser de sistema. | `company_id` nullable **solo** en `audit_log` y `jobs`. |
| 7 | `R-14` pide un índice único parcial cuando el ajuste de empresa es `block`; un índice no puede consultar otra tabla. | Flag `enforce_tax_id_unique` mantenido por trigger (y reevaluado al cambiar el ajuste). |
| 8 | `R-07` pide `version` en entidades editables, pero `03` §0.1 reemplaza el conjunto de líneas completo en cada `PATCH` del documento. | Las líneas no llevan `version` ni `created_by/updated_by`; el control optimista es del documento. |
| 9 | `R-13` habla de unicidad `(series_id, fiscal_year_id, number)`, pero `number` ya es el texto formateado `FV-2026-0001` (incluye el año). | `UNIQUE (series_id, fiscal_year_id, number_seq)` (el entero de la secuencia) **y** `UNIQUE (series_id, number)`. |
| 10 | `02` §5.2 sitúa `locale/timezone/formatos` en `Company` y `03` §1.4 los devuelve dentro de `SettingsOut`. | Se guardan en `companies`; la API los une. `company_settings` guarda el resto de ajustes (incluye `default_warehouse_id`, `default_payment_term_id`). |
| 11 | `02` R-02 declara `sessions` global, pero una sesión lleva la empresa activa. | `sessions.active_company_id` con FK compuesta `(active_company_id, user_id) → user_company_memberships(company_id, user_id)`: la BD impide activar una empresa ajena. |
| 12 | `01` (matriz) da a Almacén solo lectura en Ventas/Compras y `04` ADR-008/021 le da crear y validar albaranes/recepciones. | Se siguió ADR-008 en `seed.sql` (rol Almacén con `sales.delivery.*` y `purchasing.receipt.*`). **Resuelta (RC-13)**: la matriz de `01` adopta el seed. |
| 13 | `02` §8.2 describe `DocumentSequence(series, fiscal_year, next_number)`; la regla de fecha de ADR-010 necesita además la última fecha emitida. | Columna `last_document_date` bajo el mismo bloqueo de fila. |
| 14 | `02` §8.1 exige retención de auditoría de 5 años; `RK-01` advierte del límite de 1 GB. Son incompatibles con volumen S-05 (§10). | **Resuelta (RC-11, decisión del usuario 2026-12-08)**: 12 meses en la BD con `audit_log` particionada (mensual, §10.1) y el resto exportado comprimido a almacenamiento gratuito. S-05 sigue sin caber en Neon Free (plan B de ADR-017). |
| 15 | `ADR-019`/`03` §6: quién registra cobros/pagos está pendiente. | El esquema es neutral (permisos `treasury.payment.create_inbound/outbound` sembrados); la semilla da `create_inbound` a Ventas y `create_outbound` a Compras como propone el ADR. **Resuelta (RC-14)**: confirmado por el usuario. |
| 16 | RC-13 (revisión de coherencia): el seed difería de la matriz de `01` en 7 puntos. | **Resuelta (decisión del usuario 2026-12-08)**: se mantienen Almacén, `view_cost`, cobros (Ventas)/pagos (Compras) y aprobación de ajustes por el Gerente (la matriz se ajusta a ellos). El seed añade `inventory.warehouse.view` a Ventas (crear pedido exige elegir almacén), el permiso `core.user.export` (solo Admin, por `%`) y confirma `reporting.dashboard.view` en todos los roles salvo Empleado (en la matriz de `01` §3 Empleado tiene "—"; se retira el permiso que el seed le daba, así que el rol Empleado queda sin permisos hasta F3). |
| 17 | RC-16: `MeOut.session.expires_at` ambiguo (absoluta o por inactividad). | **Resuelta sin cambio de esquema**: `sessions.expires_at` ya es la caducidad por inactividad (se renueva con `last_seen_at`) y `absolute_expires_at` el tope de 12 h. La API expone `idle_expires_at = expires_at`. Solo se ha documentado en §4 y en un comentario de `schema.sql`. |
| 18 | RC-39: el seed nombraba el rol "Almacen" sin tilde. | **Resuelta**: el rol se llama "Almacén" (solo nombre visible; ningún código ni `checks.sql` lo usaba como clave). Los nombres de demostración restantes (usuarios, almacenes) siguen sin tilde a propósito (ASCII). La errata `03-app-login.sql` → `.sh` ya estaba corregida. |
| 19 | **Validación real (PGlite, 2026-12-08)**: `checks.sql` §6.6 esperaba `ERP11` al borrar una factura confirmada, pero el trigger `trg_no_delete_numbered` (`ERP12`) se ejecuta antes que `trg_sales_invoices_guard` (`ERP11`) por orden alfabético de nombre. El borrado sí se rechaza, pero con otro código: la prueba fallaba con un error no capturado. | **Corregido en `db/checks.sql`** (línea 190): la prueba acepta `ERP11` o `ERP12` (cualquiera de las dos defensas rechaza el borrado). El esquema no cambia. |
| 20 | `03-api.md` §2.4 define `TaxIn`/`TaxOut` con `code`, pero la tabla `taxes` no tiene esa columna (la unicidad es `(company_id, scope, name, valid_from)`). | La API implementada **omite `code`** en impuestos (el contrato real es el OpenAPI). Hay que decidir si se añade la columna `taxes.code` (migración nueva) o se retira de `03`. |
| 21 | `03-api.md` §2.2 `PUT /products/{id}/image` necesita almacenamiento de ficheros; `products` solo tiene `image_url text` y el MVP no define almacén de objetos (F2: `STORAGE_BACKEND`). | **No implementado** en la Fase A (la imagen se pospone a F2). `ProductOut.image_url` queda a `null`. |
| 22 | El resto del esquema (`schema.sql`) arrancó sin ningún error de sintaxis ni de ejecución en PGlite (PostgreSQL 17/19-dev en WASM): 259 sentencias de esquema, 146 de semilla y 15 bloques de `checks.sql`. Salvo la errata 19 no hubo que corregir nada. | Resultado de `checks.sql`: **43 `OK:` y 0 `FAIL`**, 64 tablas, 7 particiones de auditoría, vistas de integridad a 0, kardex del portátil con coste medio 528,823529 y saldo 17, antigüedad `C-00001 = 2399.0200` y `C-00002 = 580.8000`. |

## 13. Validación del SQL y trabajo pendiente

**Estado: validado con PostgreSQL real en WASM (PGlite), 2026-12-08.** No hay Docker ni `psql` en el entorno de desarrollo, así que se validó con `tools/dev-db` (PGlite 0.6.3 con `pg_trgm` y `btree_gist`, expuesto por socket) y su ejecutor de SQL `tools/dev-db/apply_sql.py`, que emula lo que usan los scripts de `psql` (`\gset`, `\echo`, `\set`; ejecuta sentencia a sentencia y lista todos los errores):

```bash
cd tools/dev-db && npm install && node server.mjs --port 5433 &     # PostgreSQL en memoria
apps/api/.venv/bin/python tools/dev-db/apply_sql.py db/schema.sql db/seed.sql db/checks.sql
```

Resultado: esquema y semilla sin errores; `checks.sql` con **43 notificaciones `OK:`, 0 `FAIL`** (la única corrección fue la errata 19 de §12). Se comprobó también, con `SET ROLE erp_app`, que los privilegios del rol de aplicación se comportan como se espera (sin `UPDATE`/`DELETE`/`TRUNCATE` sobre `audit_log` ni `stock_moves`). **Límites de PGlite**: solo admite una conexión simultánea (las pruebas de concurrencia real con `FOR UPDATE` requieren PostgreSQL de verdad: `TEST_DATABASE_URL`), no hay autenticación (solo escucha en 127.0.0.1) y se identifica como PostgreSQL 19-dev (compatible con 17 para lo que usa el esquema). Aún no se han ejecutado en un PostgreSQL 17 "de producción" (Docker/Neon).

Pendiente:
1. Repetir la validación contra PostgreSQL 17 real (`db/docker-compose.yml` o Neon) cuando haya Docker.
2. Medir los planes de §6 con `EXPLAIN (ANALYZE, BUFFERS)` sobre un generador sintético a volumen S-05 y ajustar índices (incluida la decisión de `btree_gin`).
3. Confirmar las decisiones de §12 (1, 2 y 14 en especial).
4. Hecho en parte: la migración Alembic `0001` (núcleo + maestros + almacenes + ajustes) existe en `apps/api/migrations/` y reutiliza sin cambios los bloques de `schema.sql`. Falta el test que compara `pg_dump --schema-only` de una BD migrada con una creada desde `schema.sql` (requiere `pg_dump`) y las migraciones de S3 a S6.
5. Revisar los límites actuales de Neon (almacenamiento, ventana de restauración, extensiones `pg_trgm`/`btree_gist`) antes de desplegar.
