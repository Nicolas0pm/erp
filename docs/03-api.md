> Estado: BORRADOR — pendiente de revisión del usuario

# ERP para PyME — Contratos de API

Versión 0.1 · 2026-12-08 · Base: `/api/v1` · Convenciones generales en `02-arquitectura.md` §6.

Este documento es el **contrato de partida**. La fuente ejecutable será el OpenAPI que genera FastAPI. Si los dos difieren, se corrige primero aquí y después en el código, nunca al revés sin avisar.

---

## 0. Convenciones aplicables a todos los endpoints

- **Autenticación**: cookie `erp_session`. Todo requiere sesión salvo lo marcado como 🔓 público.
- **CSRF**: cabecera `X-CSRF-Token` obligatoria en `POST/PATCH/PUT/DELETE` (salvo `/auth/login`, `/auth/password/forgot` y `/auth/password/reset`, que no tienen sesión todavía).
- **Empresa**: implícita, la `active_company_id` de la sesión. Si se pide un recurso de otra empresa, la respuesta es `404 NOT_FOUND`.
- **Permiso**: la columna "Permiso" indica el código que se exige. Sin él → `403 PERMISSION_DENIED`.
- **Tipos**: `Decimal` = string decimal (`"12.50"`); `Date` = `YYYY-MM-DD`; `DateTime` = ISO 8601 UTC; `UUID` = string.
- **Listados**: aceptan `page` (1 a 100 000; fuera de rango → `422`), `page_size` (≤ 100), `sort`, `q` y los filtros indicados. Respuesta `Page<T>` = `{ items: T[], total: int, page: int, page_size: int }`.
- **Exportar**: todo listado marcado con 📤 tiene `GET <ruta>/export` (CSV, mismos filtros, permiso `.export`; p. ej. `core.user.export` para `/users`).
- **Concurrencia**: los `PATCH` y las acciones de estado sobre entidades con `version` exigen `{"version": n}` en el cuerpo → `409 VERSION_CONFLICT` si no coincide.
- **`403 DEMO_READ_ONLY`**: cualquier escritura de una sesión de demostración (§1.1). El frontend debe tratarlo como un aviso ("la demo es de solo lectura"), no como un fallo.
- **Errores**: Problem Details (§6.5 de arquitectura). En cada endpoint solo se listan los códigos específicos. Siempre pueden darse 401, 403, 404, 413, 422 y 429 según corresponda.
- **Tamaño del cuerpo**: máximo 1 MB en JSON y `MAX_UPLOAD_MB` (10 por defecto) en `multipart/form-data`; por encima → `413 PAYLOAD_TOO_LARGE`, antes de autenticar y también sin `Content-Length` (chunked).
- **Concurrencia en BD**: una actualización que pierde la carrera con otra transacción (`StaleDataError`) devuelve `409 VERSION_CONFLICT`; un interbloqueo o fallo de serialización de PostgreSQL (`40P01`, `40001`) devuelve `409 CONCURRENT_MODIFICATION` con `Retry-After: 1` (el cliente puede reintentar).

### 0.1 Esquemas comunes

```ts
// Línea de documento comercial (presupuesto, pedido, factura, orden de compra, factura proveedor)
DocumentLineIn {
  id?: UUID                      // presente = actualizar línea existente; ausente = nueva
  product_id?: UUID              // null permitido para líneas de texto/servicio libre
  description: string            // por defecto, nombre del producto
  quantity: Decimal              // > 0
  uom_id: UUID                   // misma categoría que la unidad base del producto
  unit_price: Decimal            // ≥ 0; con o sin impuestos según prices_include_tax del documento
  discount_percent: Decimal      // 0..100, por defecto "0"
  tax_ids: UUID[]                // ámbito coherente con el documento (sale/purchase)
  sequence: int                  // orden de visualización
}
DocumentLineOut = DocumentLineIn & {
  id: UUID
  line_subtotal: Decimal         // base imponible de la línea (sin impuestos, tras descuento)
  line_total: Decimal            // con impuestos (informativo)
  taxes: { tax_id: UUID, name: string, rate: Decimal }[]
}

Totals {
  currency_code: string
  subtotal: Decimal              // suma de bases
  tax_total: Decimal
  total: Decimal
  tax_breakdown: { tax_id: UUID, name: string, rate: Decimal, base: Decimal, amount: Decimal }[]
}

PartnerSnapshot { partner_id: UUID, code: string, name: string, tax_id: string|null,
                  address: AddressOut }        // congelado al confirmar (R-10)

AuditStamp { created_at: DateTime, created_by: UserRef, updated_at: DateTime, updated_by: UserRef }
UserRef { id: UUID, name: string }
RelatedDocRef { type: string, id: UUID, number: string|null, status: string, date: Date }
```

Las líneas se editan con **reemplazo completo**: en el `PATCH` de un documento, el array `lines`, si se envía, representa el conjunto final. Las líneas con `id` se actualizan, las que no tienen `id` se crean y las que faltan se borran. Solo se permite en estado `draft` (si no, `409 INVALID_STATE_TRANSITION`).

### 0.2 Cabecera común de documentos comerciales

```ts
CommercialDocIn {
  partner_id: UUID               // cliente o proveedor según el documento
  date: Date                     // por defecto: hoy en la zona de la empresa
  currency_code?: string         // F1: solo moneda base (otra → 422 CURRENCY_NOT_SUPPORTED); F2 libre
  exchange_rate?: Decimal        // F1: ignorado (=1)
  prices_include_tax: boolean    // por defecto: ajuste de empresa
  payment_term_id?: UUID         // por defecto: el del tercero
  payment_method_id?: UUID
  invoice_address_id?: UUID      // por defecto: dirección fiscal del tercero
  delivery_address_id?: UUID
  salesperson_id?: UUID          // solo ventas
  notes?: string                 // texto visible en el PDF
  internal_notes?: string
  lines: DocumentLineIn[]
}
CommercialDocOut = CommercialDocIn & AuditStamp & {
  id: UUID, number: string|null, status: string, version: int,
  partner: PartnerSnapshot, lines: DocumentLineOut[], totals: Totals,
  related: RelatedDocRef[]       // origen y destinos directos
}
```

---

## 1. Núcleo (`core`)

### 1.1 Autenticación y sesión

| Método y ruta | Permiso | Request | Response | Errores específicos |
|---|---|---|---|---|
| `POST /auth/login` 🔓 | — | `{ email, password }` | `200 MeOut` + cookies `erp_session`, `erp_csrf` | `401 INVALID_CREDENTIALS` (idéntica para email desconocido, clave errónea y cuenta bloqueada: no se revela el bloqueo; tras 5 fallos la cuenta rechaza el acceso 15 min aunque la clave sea correcta), `429 TOO_MANY_ATTEMPTS`. **Ya no se devuelve `429 ACCOUNT_LOCKED`** |
| `POST /auth/demo` 🔓 | — | — (sin cuerpo ni CSRF previo) | `200 MeOut` (`is_demo: true`) + cookies `erp_session`, `erp_csrf` | `404 NOT_FOUND` si `DEMO_ENABLED=false`, `503 DEMO_NOT_READY` (la empresa demo aún se está sembrando), `429 TOO_MANY_ATTEMPTS` (límite propio por IP: `DEMO_RATE_LIMIT_PER_MINUTE`, 10) |
| `POST /auth/logout` | sesión | — | `204` (borra cookies e invalida la sesión) | — |
| `GET /auth/me` | sesión | — | `200 MeOut` | `401 SESSION_EXPIRED` |
| `POST /auth/session/company` | sesión | `{ company_id }` | `200 MeOut` | `403 COMPANY_NOT_ALLOWED` |
| `POST /auth/password/change` | sesión | `{ current_password, new_password }` | `204` (invalida las demás sesiones) | `422 WRONG_PASSWORD`, `422 PASSWORD_TOO_WEAK` |
| `POST /auth/password/forgot` 🔓 | — | `{ email }` | `202` siempre | `429 TOO_MANY_ATTEMPTS` |
| `POST /auth/password/reset` 🔓 | — | `{ token, new_password }` | `204` | `400 TOKEN_INVALID_OR_EXPIRED`, `422 PASSWORD_TOO_WEAK` |

```ts
MeOut {
  user: { id, email, name, locale: string|null }
  active_company: { id, name, base_currency: string, locale: string, timezone: string,
                    date_format: string, logo_url: string|null }
  companies: { id, name }[]                 // asignadas; si length==1 la UI oculta el selector
  permissions: string[]                     // efectivos en la empresa activa
  is_demo: boolean                          // true solo en sesiones de demostración (solo lectura); false en las demás
  session: { idle_timeout_minutes: int,
             idle_expires_at: DateTime,   // caducidad por inactividad (se renueva con cada petición); la UI avisa con esta
             expires_at: DateTime }       // caducidad absoluta (12 h desde el login)
}
```

**Acceso de demostración (solo lectura, sin credenciales).** Con `DEMO_ENABLED=true`, `POST /auth/demo` abre una sesión del usuario de sistema `demo@vivero.invalid` en la empresa ficticia *Vivero Los Andes S.A.S.* (COP, ~6 meses de historia sembrada con la propia API; `erp.cli seed-demo`, o automáticamente al arrancar la API si no existe). La sesión caduca a las `DEMO_SESSION_HOURS` (2 h, absolutas) y devuelve lo mismo que el login (`MeOut` + cookies). Garantías, en capas:
- **Rol** *Demo (solo lectura)*: todos los permisos `*.view`, `*.export` y `masterdata.product.view_cost` (es una demo: los costes se ven), y **ninguno** de crear/editar/aprobar/anular ni `core.user.*`, `core.role.*` ni `core.audit.*` (nombres y emails de personas, IP y rastro de acciones). Un rol demo sin `core.role.view` oculta *Usuarios* y *Roles* en la UI. Una migración o permiso nuevo de lectura se añade al rol al siguiente arranque (el seed resincroniza el rol).
- **Guard en servidor**: en una sesión demo cualquier método distinto de `GET/HEAD/OPTIONS` responde `403 DEMO_READ_ONLY` **antes** de comprobar permisos (aunque el rol tuviera el permiso), salvo `POST /auth/logout`. Tampoco puede cambiar de empresa (`POST /auth/session/company`), cambiar contraseña ni pedir restablecimiento.
- **Sin contraseña**: `POST /auth/login` con el email demo falla siempre (`401 INVALID_CREDENTIALS`); `POST /auth/password/forgot` responde `202` sin generar token. Ningún usuario puede crear ni reasignar ese email (`409 DUPLICATE`).
- **Aislamiento**: el usuario demo solo es miembro de la empresa demo y ningún usuario real lo es; no aparece en los listados de usuarios de otras empresas y las empresas reales no ven la demo (filtro multiempresa normal).
- Cada sesión demo se registra en el log (`demo_session_started`) pero no en `audit_log` (endpoint público).

### 1.2 Usuarios (RF-NUC-002)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /users` 📤 | `core.user.view` (exportar: `core.user.export`) | filtros `q`, `is_active`, `role_id` | `Page<UserOut>` | |
| `POST /users` | `core.user.create` | `UserCreate` | `201 UserOut` | `409 DUPLICATE` (email ya en **esta** empresa), `403 CANNOT_GRANT`. Si el email existe en otra empresa no se revela: se añade la membresía con los roles pedidos (sin tocar clave ni nombre del usuario) y se responde igual que un alta nueva |
| `GET /users/{id}` | `core.user.view` | — | `UserOut` | |
| `PATCH /users/{id}` | `core.user.edit` | `{ version, name?, email?, locale? }` | `UserOut` | `409 DUPLICATE`; cambiar `email` exige dominar al usuario (ver abajo): `403 USER_IN_OTHER_COMPANY`, `403 TARGET_MORE_PRIVILEGED` |
| `POST /users/{id}/deactivate` | `core.user.edit` | `{ version }` | `UserOut` (invalida sesiones) | `409 CANNOT_DEACTIVATE_SELF`, `403 USER_IN_OTHER_COMPANY`, `403 TARGET_MORE_PRIVILEGED` |
| `POST /users/{id}/activate` | `core.user.edit` | `{ version }` | `UserOut` | `403 USER_IN_OTHER_COMPANY`, `403 TARGET_MORE_PRIVILEGED` |
| `POST /users/{id}/unlock` | `core.user.edit` | — | `204` | |
| `POST /users/{id}/password-reset` | `core.user.edit` | `{ send_email: boolean }` | `200 { reset_url: string\|null }` (URL solo si `send_email=false` **y no hay SMTP configurado**; con SMTP el enlace siempre se envía por correo al usuario y `reset_url` es `null`) | `409 SMTP_NOT_CONFIGURED` si `send_email=true` y no hay SMTP, `403 USER_IN_OTHER_COMPANY`, `403 TARGET_MORE_PRIVILEGED` |
| `PUT /users/{id}/company-roles` | `core.role.edit` | `{ assignments: { company_id, role_ids: UUID[], is_default: bool }[] }` | `UserOut` | `422 ROLE_NOT_IN_COMPANY`, `403 CANNOT_GRANT`, `403 COMPANY_NOT_ALLOWED`. Puede asignar empresas distintas de la activa si el actor es miembro de ellas con `core.role.edit` |
| `DELETE /users/{id}` | `core.user.edit` | — | `204` | `409 HAS_DEPENDENCIES` (tiene historial → solo desactivar) |

**Delegación de permisos (auditoría S1/S2).** Nadie concede ni toca más de lo que tiene:
- *Dominar al usuario*: restablecer contraseña, cambiar email y (des)activar afectan a la cuenta en **todas** sus empresas. El actor debe tener `core.user.edit` en cada empresa activa del usuario y permisos efectivos que incluyan los del usuario en cada una; si no, `403 USER_IN_OTHER_COMPANY` (falta `core.user.edit` en alguna empresa del usuario) o `403 TARGET_MORE_PRIVILEGED`. Sobre uno mismo no se exige. La auditoría se registra también en las demás empresas del usuario.
- *No se concede lo que no se tiene*: al crear, editar o copiar (`copy_from_role_id`) un rol, y al asignar **o retirar** roles de un usuario, todos los permisos implicados deben estar en los del actor → `403 CANNOT_GRANT` (`codes[]` lista los permisos que faltan).
- `PATCH /roles/{id}` sobre un rol que el actor tiene asignado → `403 CANNOT_EDIT_OWN_ROLES`.

```ts
UserCreate { email, name, password?: string /* si falta: se genera enlace de alta */,
             assignments: { company_id, role_ids: UUID[], is_default: bool }[] }
UserOut { id, email, name, is_active, locked_until: DateTime|null, last_login_at: DateTime|null,
          assignments: { company_id, company_name, roles: { id, name }[], is_default }[], version }
```

### 1.3 Roles y permisos (RF-NUC-003)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /permissions` | `core.role.view` | — | `{ module, resource, action, code, label_key }[]` | |
| `GET /roles` | `core.role.view` | — | `RoleOut[]` (empresa activa) | |
| `POST /roles` | `core.role.create` | `{ name, description?, permission_codes: string[], copy_from_role_id? }` | `201 RoleOut` | `409 DUPLICATE`, `422 UNKNOWN_PERMISSION` |
| `GET /roles/{id}` | `core.role.view` | — | `RoleOut` | |
| `PATCH /roles/{id}` | `core.role.edit` | `{ version, name?, description?, permission_codes? }` | `RoleOut` | `409 SYSTEM_ROLE_READONLY` (permisos de rol de sistema) |
| `DELETE /roles/{id}` | `core.role.edit` | — | `204` | `409 SYSTEM_ROLE_READONLY`, `409 HAS_DEPENDENCIES` |

`RoleOut { id, name, description, is_system, permission_codes: string[], user_count, version }`

### 1.4 Empresa, ajustes y ejercicios (RF-NUC-004, 007)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /companies/current` | sesión | — | `CompanyOut` | |
| `PATCH /companies/current` | `core.company.edit` | `CompanyUpdate` | `CompanyOut` | `422 CURRENCY_LOCKED` (no se cambia la moneda base si hay documentos) |
| `PUT /companies/current/logo` | `core.company.edit` | `multipart/form-data` `file` (solo PNG o JPEG válidos y completos, ≤ 512 KB; **SVG ya no se admite**) | `200 { logo_url }` | `413 PAYLOAD_TOO_LARGE`, `422 UNSUPPORTED_FILE_TYPE` |
| `GET /companies/current/logo` | sesión | — | binario de imagen (`Content-Disposition: inline; filename="logo.png"`; un SVG heredado se sirve como `attachment`) | |
| `GET /companies/current/settings` | sesión | — | `SettingsOut` | |
| `PATCH /companies/current/settings` | `core.company.edit` | `SettingsUpdate` | `SettingsOut` | |
| `GET /fiscal-years` | `core.company.view` | — | `FiscalYearOut[]` | |
| `POST /fiscal-years` | `core.company.edit` | `{ code, start_date, end_date }` | `201 FiscalYearOut` | `409 OVERLAPPING_FISCAL_YEAR` |
| `POST /companies` | `core.company.create` (solo admin global) | `CompanyCreate` | `201 CompanyOut` | Existe desde F1 para el *setup* y el seed. La interfaz llega en F2 |

```ts
CompanyOut { id, legal_name, trade_name, tax_id, address: AddressOut, base_currency,
             fiscal_year_start_month: int, logo_url, version }
SettingsOut { locale, timezone, date_format, session_idle_minutes,
              default_prices_include_tax: bool, tax_id_uniqueness: "warn"|"block",
              default_warehouse_id: UUID|null, default_payment_term_id: UUID|null, version }
FiscalYearOut { id, code, start_date, end_date, status: "open"|"closed" }
AddressOut/AddressIn { street, street2?, city, postal_code, province?, country_code /* ISO-3166 alfa-2 */ }
```

### 1.5 Series de numeración (RF-NUC-006)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /document-series` | `core.company.view` | filtro `document_type` | `SeriesOut[]` | |
| `POST /document-series` | `core.company.edit` | `{ document_type, code, prefix, padding: int(3..8), is_default: bool }` | `201 SeriesOut` | `409 DUPLICATE` |
| `PATCH /document-series/{id}` | `core.company.edit` | `{ version, prefix?, padding?, is_default?, is_active? }` | `SeriesOut` | `409 SERIES_IN_USE` (no se cambia el prefijo ni el relleno si ya hay números emitidos) |

`SeriesOut { id, document_type, code, prefix, padding, is_default, is_active, next_numbers: { fiscal_year_code, next_number }[], version }`
Valores de `document_type`: `sales_quote, sales_order, sales_delivery, sales_invoice, sales_credit_note, purchase_order, purchase_receipt, supplier_invoice, inventory_adjustment, payment_in, payment_out`.

### 1.6 Auditoría (RF-NUC-008/009)

| Método y ruta | Permiso | Request | Response |
|---|---|---|---|
| `GET /audit-logs` 📤 | `core.audit.view` | filtros `user_id`, `entity_type`, `entity_id`, `parent_entity_id`, `action`, `date_from`, `date_to` | `Page<AuditOut>` (orden por defecto `-occurred_at`) |
| `GET /audit-logs/{id}` | `core.audit.view` | — | `AuditOut` |

`AuditOut { id, occurred_at, user: UserRef|null, entity_type, entity_id, parent_entity_type, parent_entity_id, action, changes: Record<string, [any, any]>, request_id, ip }`
No hay `POST/PATCH/DELETE`.

### 1.7 Transversales

| Método y ruta | Permiso | Descripción |
|---|---|---|
| `GET /health` 🔓 | — | `200 { status: "ok", version }` sin tocar BD |
| `GET /health/ready` 🔓 | — | `200` si la BD responde; `503` si no |
| `GET /documents/{type}/{id}/related` | `view` del tipo | `{ origin: RelatedDocRef[], targets: RelatedDocRef[] }` (trazabilidad) |
| `GET /admin/system-status` | `core.company.edit` | `{ db_size_bytes, db_limit_bytes, last_backup_at, last_integrity_check: { at, ok } }` |
| `POST /internal/cron/{task}` | cabecera `X-Cron-Secret` | Tareas programadas (F2+). `task ∈ { backup-report, integrity-check, ... }` |

---

## 2. Maestros (`masterdata`)

### 2.1 Clientes y proveedores (RF-MAE-001/002/003/013)

Los dos recursos usan la entidad `Partner` (ADR-020). `/customers` lista los que tienen `is_customer = true` y exige permisos `masterdata.customer.*`. `/suppliers` hace lo mismo con `is_supplier` y `masterdata.supplier.*`.

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /customers` 📤 | `masterdata.customer.view` | filtros `q`, `is_active`, `salesperson_id` | `Page<PartnerListItem>` | |
| `POST /customers` | `masterdata.customer.create` | `PartnerIn` | `201 PartnerOut` (+ `warnings[]`) | `409 DUPLICATE` (código), `409 DUPLICATE_TAX_ID` (si `block`) |
| `GET /customers/{id}` | `…customer.view` | — | `PartnerOut` | |
| `PATCH /customers/{id}` | `…customer.edit` | `PartnerIn` parcial + `version` | `PartnerOut` | igual que `POST` |
| `POST /customers/{id}/deactivate` · `/activate` | `…customer.edit` | `{ version }` | `PartnerOut` | |
| `DELETE /customers/{id}` | `…customer.edit` | — | `204` | `409 HAS_DEPENDENCIES` (RF-MAE-013) |
| `GET /suppliers` … (mismas rutas) | `masterdata.supplier.*` | | | |
| `POST /customers/{id}/enable-supplier` | `masterdata.supplier.create` | — | `PartnerOut` | Marca un cliente existente también como proveedor sin duplicarlo (y al revés con `/suppliers/{id}/enable-customer`) |
| `GET /partners/tax-id-check?tax_id=&exclude_id=` | `…customer.view` o `…supplier.view` | — | `{ matches: { id, code, name, is_customer, is_supplier }[] }` | |

```ts
PartnerIn {
  code?: string                   // si falta, se autogenera (C-00001 / P-00001)
  name: string, trade_name?: string, tax_id?: string, email?: string, phone?: string, website?: string
  currency_code?: string          // por defecto: moneda base
  // perfil cliente
  customer_payment_term_id?: UUID, customer_payment_method_id?: UUID,
  credit_limit?: Decimal|null, salesperson_id?: UUID, pricelist_id?: UUID /* F2 */
  // perfil proveedor
  supplier_payment_term_id?: UUID, supplier_payment_method_id?: UUID
  addresses: { id?: UUID, type: "billing"|"delivery", label?: string, is_default: bool, ...AddressIn }[]
                                  // exactamente una dirección "billing" con is_default
  contacts: { id?: UUID, name, role?: string, email?, phone?, is_primary: bool }[]
  bank_accounts: { id?: UUID, iban: string, bic?: string, holder?: string, is_default: bool }[]   // IBAN validado (mod-97)
  notes?: string
}
PartnerOut = PartnerIn & AuditStamp & { id, code, is_customer, is_supplier, is_active, version,
                                         warnings?: { code: "DUPLICATE_TAX_ID", matches: [...] }[] }
PartnerListItem { id, code, name, tax_id, city, email, phone, is_active }
```

### 2.2 Productos y categorías (RF-MAE-004/005)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /products` 📤 | `masterdata.product.view` | filtros `q` (SKU, nombre, código de barras), `type`, `category_id` (incluye descendientes), `is_active` | `Page<ProductListItem>` | |
| `GET /products/lookup?code=` | `masterdata.product.view` | SKU o código de barras exacto | `ProductOut` | `404` |
| `POST /products` | `masterdata.product.create` | `ProductIn` | `201 ProductOut` | `409 DUPLICATE` (SKU, código de barras) |
| `GET /products/{id}` | `…view` | — | `ProductOut` (incluye `stock_summary` si tiene `inventory.stock.view`) | |
| `PATCH /products/{id}` | `…edit` | `ProductIn` parcial + `version` | `ProductOut` | `409 UOM_LOCKED` (no se cambia la unidad base ni `type=storable` si hay movimientos) |
| `POST /products/{id}/deactivate` · `/activate` | `…edit` | `{ version }` | `ProductOut` | |
| `DELETE /products/{id}` | `…edit` | — | `204` | `409 HAS_DEPENDENCIES` |
| `PUT /products/{id}/image` | `…edit` | multipart (≤ 1 MB, PNG/JPEG/WebP) | `{ image_url }` | `413`, `422 UNSUPPORTED_FILE_TYPE` |
| `GET /product-categories` | `…view` | — | `CategoryOut[]` (lista plana con `parent_id`, `path`, `depth`) | |
| `POST /product-categories` | `…create` | `{ name, parent_id? }` | `201 CategoryOut` | `409 DUPLICATE` (nombre bajo el mismo padre) |
| `PATCH /product-categories/{id}` | `…edit` | `{ version, name?, parent_id? }` | `CategoryOut` | `409 CATEGORY_CYCLE` |
| `DELETE /product-categories/{id}` | `…edit` | — | `204` | `409 HAS_DEPENDENCIES` |

```ts
ProductIn { sku: string, name, description?, type: "storable"|"consumable"|"service",
            category_id?: UUID, uom_id: UUID, purchase_uom_id?: UUID,
            sale_price: Decimal, standard_cost: Decimal /* coste inicial sin stock; en ProductOut es null sin `masterdata.product.view_cost` */,
            barcode?: string, sale_tax_ids: UUID[], purchase_tax_ids: UUID[], notes? }
ProductOut = ProductIn & AuditStamp & { id, is_active, image_url, avg_cost: Decimal /* si permiso */,
             stock_summary?: { on_hand, reserved, available, incoming }, version }
ProductListItem { id, sku, name, type, category_name, uom_code, sale_price, is_active }
```

### 2.3 Unidades de medida (RF-MAE-006)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /uom-categories` | `masterdata.uom.view` | — | `{ id, name, uoms: UomOut[] }[]` | |
| `POST /uom-categories` | `masterdata.uom.create` | `{ name, reference_uom: { code, name, rounding } }` | `201` | |
| `POST /uoms` | `masterdata.uom.create` | `{ category_id, code, name, ratio: Decimal /* unidades de referencia que contiene */, rounding: Decimal }` | `201 UomOut` | `409 DUPLICATE` |
| `PATCH /uoms/{id}` | `masterdata.uom.edit` | `{ version, name?, rounding?, ratio? }` | `UomOut` | `409 UOM_IN_USE` (no se cambia el `ratio` si se ha usado) |
| `DELETE /uoms/{id}` | `masterdata.uom.edit` | — | `204` | `409 HAS_DEPENDENCIES` |

`UomOut { id, category_id, code, name, ratio, rounding, is_reference, is_active, version }`. Ejemplo: Unidad (referencia, ratio 1), Caja12 (ratio 12).

### 2.4 Impuestos (RF-MAE-007)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /taxes` | `masterdata.tax.view` | filtros `scope`, `is_active`, `valid_on` (Date) | `TaxOut[]` | |
| `POST /taxes` | `masterdata.tax.create` | `TaxIn` | `201 TaxOut` | `409 DUPLICATE` |
| `PATCH /taxes/{id}` | `masterdata.tax.edit` | `TaxIn` parcial + `version` | `TaxOut` | `409 TAX_IN_USE` (la tasa no se cambia si se ha usado: se crea un impuesto nuevo con otra vigencia) |
| `POST /taxes/{id}/deactivate` · `/activate` | `masterdata.tax.edit` | `{ version }` | `TaxOut` | |

`TaxIn { name, code, rate: Decimal /* -100..100 */, scope: "sale"|"purchase", ledger_account_code?: string, valid_from?: Date, valid_to?: Date }`

### 2.5 Monedas y tipos de cambio (RF-MAE-008)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /currencies` | `masterdata.currency.view` | `enabled_only` | `{ code, name, symbol, decimals, enabled }[]` | |
| `PUT /currencies/{code}/enabled` | `masterdata.currency.edit` | `{ enabled: bool }` | `204` | `409 BASE_CURRENCY` |
| `GET /currencies/{code}/rates` | `masterdata.currency.view` | `date_from`, `date_to` | `Page<{ id, date, rate }>` | |
| `POST /currencies/{code}/rates` | `masterdata.currency.edit` | `{ date, rate: Decimal /* unidades de moneda base por 1 unidad */ }` | `201` | `409 DUPLICATE` (fecha) |
| `GET /currencies/{code}/rate-on?date=` | `masterdata.currency.view` | — | `{ date, rate }` (vigente en esa fecha) | `404 NO_RATE` |

### 2.6 Condiciones y métodos de pago (RF-MAE-012)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /payment-terms` | `masterdata.payment_term.view` | — | `PaymentTermOut[]` | |
| `POST /payment-terms` | `…create` | `{ name, lines: { percent: Decimal, days: int, end_of_month: bool }[] }` (suma de `percent` = 100) | `201` | `422 PERCENT_SUM_NOT_100` |
| `PATCH /payment-terms/{id}` | `…edit` | idem + `version` | | |
| `DELETE /payment-terms/{id}` | `…edit` | — | `204` | `409 HAS_DEPENDENCIES` |
| `GET /payment-terms/{id}/simulate?date=&amount=` | `…view` | — | `{ due_date, amount }[]` | |
| `GET/POST/PATCH/DELETE /payment-methods[/{id}]` | `masterdata.payment_method.*` | `{ name, code, kind: "cash"\|"transfer"\|"card"\|"promissory_note"\|"other" }` | | |

---

## 3. Inventario (`inventory`)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /inventory/warehouses` | `inventory.warehouse.view` (también Ventas, para elegir almacén en los pedidos; RC-13) | `is_active` | `WarehouseOut[]` | |
| `POST /inventory/warehouses` | `inventory.warehouse.create` | `{ code, name, address?: AddressIn, allow_negative_stock: bool }` | `201` | `409 DUPLICATE` |
| `PATCH /inventory/warehouses/{id}` | `inventory.warehouse.edit` | parcial + `version` | | |
| `POST /inventory/warehouses/{id}/deactivate` | `inventory.warehouse.edit` | `{ version }` | | `409 WAREHOUSE_HAS_STOCK` |
| `GET /inventory/stock` 📤 | `inventory.stock.view` | filtros `product_id`, `warehouse_id`, `category_id`, `q`, `only_with_stock`, `only_negative` | `Page<StockRow>` | |
| `GET /inventory/moves` 📤 | `inventory.stock.view` | filtros `product_id`, `warehouse_id`, `move_type`, `date_from`, `date_to`, `source_type` | `Page<StockMoveOut>` | |
| `GET /inventory/products/{id}/kardex` 📤 | `inventory.stock.view` | `warehouse_id?` (sin él, todos), `date_from`, `date_to` | `KardexOut` | |
| `GET /inventory/adjustments` 📤 | `inventory.adjustment.view` | `status`, `warehouse_id`, `date_from`, `date_to` | `Page<AdjustmentListItem>` | |
| `POST /inventory/adjustments` | `inventory.adjustment.create` | `AdjustmentIn` | `201 AdjustmentOut` (`draft`, numerado) | |
| `GET /inventory/adjustments/{id}` | `…view` | — | `AdjustmentOut` | |
| `PATCH /inventory/adjustments/{id}` | `…edit` | `AdjustmentIn` parcial + `version` | | `409 INVALID_STATE_TRANSITION` |
| `POST /inventory/adjustments/{id}/confirm` | `inventory.adjustment.approve` | `{ version }` | `AdjustmentOut` (`confirmed`) | `409 INSUFFICIENT_STOCK` (con `errors[]` por línea) |
| `POST /inventory/adjustments/{id}/cancel` | `inventory.adjustment.cancel` | `{ version }` | | `409` si está confirmado |
| `GET /inventory/integrity-check` | `inventory.stock.approve` | — | `{ ok: bool, mismatches: { product_id, warehouse_id, level_qty, moves_qty }[] }` | |

```ts
StockRow { product: { id, sku, name, uom_code }, warehouse: { id, code, name },
           on_hand: Decimal, reserved: Decimal, available: Decimal, incoming: Decimal,
           avg_cost?: Decimal, value?: Decimal }          // coste/valor solo con permiso masterdata.product.view_cost (*)
StockMoveOut { id, date, move_type, product: {...}, warehouse: {...}, quantity: Decimal,
               unit_cost: Decimal, total_value: Decimal, source: RelatedDocRef, user: UserRef, created_at }
KardexOut { product, warehouse: {...}|null, opening: { quantity, value },
            rows: { move: StockMoveOut, qty_in: Decimal, qty_out: Decimal, balance_qty: Decimal,
                    avg_cost_after: Decimal, balance_value: Decimal }[],    // paginado: page/page_size
            total: int, page: int, page_size: int }
AdjustmentIn { warehouse_id, date, reason: string /* obligatorio, ≥ 3 caracteres */,
               lines: { id?, product_id, quantity_delta: Decimal /* ≠ 0, con signo */,
                        unit_cost?: Decimal /* solo si delta > 0 y no hay stock */, note? }[] }
```
(*) Permiso adicional `masterdata.product.view_cost` (los costes son sensibles para el rol Ventas). Por defecto lo tienen Admin, Gerente, Compras, Almacén y Contabilidad.

> No hay endpoints para crear movimientos de stock directamente. Los movimientos solo nacen de albaranes, recepciones y ajustes.

---

## 4. Ventas (`sales`)

### 4.1 Presupuestos (RF-VEN-001/002/003)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /sales/quotes` 📤 | `sales.quote.view` | `status` (incluye `expired` calculado), `customer_id`, `salesperson_id`, `date_from`, `date_to`, `total_from`, `total_to`, `q` | `Page<DocListItem>` | |
| `POST /sales/quotes` | `sales.quote.create` | `CommercialDocIn & { valid_until: Date }` | `201 QuoteOut` (numerado, `draft`) | `422 PARTNER_INACTIVE`, `422 PRODUCT_INACTIVE`, `422 TAX_SCOPE_MISMATCH`, `422 UOM_CATEGORY_MISMATCH` |
| `GET /sales/quotes/{id}` | `…view` | — | `QuoteOut` | |
| `PATCH /sales/quotes/{id}` | `…edit` | parcial + `version` | `QuoteOut` | `409 INVALID_STATE_TRANSITION` (solo `draft`, o `sent` con vuelta a `draft`) |
| `POST /sales/quotes/{id}/send` | `…edit` | `{ version }` | `QuoteOut` (`sent`) | |
| `POST /sales/quotes/{id}/accept` | `…edit` | `{ version }` | (`accepted`) | `409 QUOTE_EXPIRED` |
| `POST /sales/quotes/{id}/reject` | `…edit` | `{ version, reason? }` | (`rejected`) | |
| `POST /sales/quotes/{id}/reopen` | `…edit` | `{ version, valid_until }` | (`draft`) | |
| `POST /sales/quotes/{id}/cancel` | `sales.quote.cancel` | `{ version }` | (`cancelled`) | |
| `POST /sales/quotes/{id}/convert-to-order` | `sales.order.create` | `{ version, warehouse_id?, promised_date? }` | `201 OrderOut` (`draft`, líneas copiadas, `quote_id`) | `409 QUOTE_NOT_ACCEPTED`, `409 ALREADY_CONVERTED` |
| `POST /sales/quotes/{id}/duplicate` | `sales.quote.create` | — | `201 QuoteOut` | |
| `GET /sales/quotes/{id}/pdf` | `…view` | — | `application/pdf` | |

`QuoteOut = CommercialDocOut & { valid_until, effective_status /* expired si aplica */, order_id: UUID|null }`
`DocListItem { id, number, date, partner: { id, code, name }, status, effective_status?, total, currency_code, salesperson?: UserRef, payment_status?, delivery_status?, invoice_status? }`

### 4.2 Pedidos (RF-VEN-004)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /sales/orders` 📤 | `sales.order.view` | `status`, `delivery_status`, `invoice_status`, `customer_id`, `salesperson_id`, `date_from/to`, `promised_from/to`, `total_from/to`, `q` | `Page<DocListItem>` | |
| `POST /sales/orders` | `sales.order.create` | `CommercialDocIn & { warehouse_id, promised_date? }` | `201 OrderOut` | como en presupuestos |
| `GET /sales/orders/{id}` | `…view` | — | `OrderOut` | |
| `PATCH /sales/orders/{id}` | `…edit` | parcial + `version` | | `409` si no es `draft` |
| `POST /sales/orders/{id}/confirm` | `sales.order.approve` | `{ version }` | `OrderOut` (`confirmed` + reservas) | `409 INVALID_STATE_TRANSITION`. F2: `409 CREDIT_LIMIT_EXCEEDED` → crea `ApprovalRequest` |
| `POST /sales/orders/{id}/cancel` | `sales.order.cancel` | `{ version, reason }` | (`cancelled`, libera reservas) | `409 ORDER_HAS_DELIVERIES_OR_INVOICES` |
| `POST /sales/orders/{id}/reserve` | `sales.order.edit` | `{ version }` | Reintenta reservar lo pendiente sin reserva | |
| `GET /sales/orders/{id}/pending-lines` | `…view` | `for=delivery\|invoice` | `{ order_line_id, product, description, ordered, delivered, invoiced, pending, reserved }[]` | |
| `GET /sales/orders/{id}/pdf` | `…view` | — | PDF | |

`OrderOut = CommercialDocOut & { warehouse: {id, code, name}, promised_date, quote_id, delivery_status, invoice_status, lines: (DocumentLineOut & { qty_delivered, qty_invoiced, qty_reserved, quote_line_id })[] }`

`delivery_status`: los servicios no se entregan, así que cuentan como entregados; un pedido solo de servicios nace `delivered` y no aparece en `orders_pending_delivery` (decisión B3). **`line_total` es informativo**: con `tax_rounding='document'` la suma de `line_total` puede diferir en 1 céntimo del total del documento (manda el total y el desglose de impuestos; con `'line'` sí cuadra) (decisión B1).

### 4.3 Albaranes (RF-VEN-006)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /sales/deliveries` 📤 | `sales.delivery.view` | `status`, `customer_id`, `order_id`, `warehouse_id`, `date_from/to`, `q`, `uninvoiced_only` | `Page<DeliveryListItem>` | |
| `POST /sales/deliveries` | `sales.delivery.create` | `{ order_id, warehouse_id?, date, notes?, lines?: { order_line_id, quantity: Decimal }[] }` (sin `lines` = todo lo pendiente) | `201 DeliveryOut` (`draft`, numerado) | `409 ORDER_NOT_CONFIRMED`, `422 QUANTITY_EXCEEDS_PENDING`, `422 SERVICE_LINE_NOT_DELIVERABLE` |
| `GET /sales/deliveries/{id}` | `…view` | — | `DeliveryOut` | |
| `PATCH /sales/deliveries/{id}` | `…edit` | `{ version, date?, notes?, lines? }` | | `409` si no es `draft` |
| `POST /sales/deliveries/{id}/validate` | `sales.delivery.approve` | `{ version }` | `DeliveryOut` (`validated`): crea movimientos `sale_out`, consume reservas y actualiza `qty_delivered` | `409 INSUFFICIENT_STOCK` (`errors[]` por línea), `422 QUANTITY_EXCEEDS_PENDING` (recalculado) |
| `POST /sales/deliveries/{id}/cancel` | `sales.delivery.cancel` | `{ version }` | (`cancelled`) | `409` si ya está validado |
| `GET /sales/deliveries/{id}/pdf` | `…view` | — | PDF (con o sin precios: `?prices=true`) | |

`DeliveryOut { id, number, status, date, order: RelatedDocRef, partner: PartnerSnapshot, warehouse, delivery_address, lines: { id, order_line_id, product, description, quantity, uom, unit_cost?: Decimal /* tras validar, con permiso */ }[], related, version, ...AuditStamp }`

### 4.4 Facturas de venta y rectificativas (RF-VEN-007/008/009/015)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /sales/invoices` 📤 | `sales.invoice.view` | `type` (`invoice\|credit_note`), `status`, `payment_status` (incluye `overdue`), `customer_id`, `salesperson_id`, `date_from/to`, `due_from/to`, `total_from/to`, `series_id`, `q` | `Page<DocListItem>` | |
| `POST /sales/invoices` | `sales.invoice.create` | `CommercialDocIn & { series_id?, due_date_override?: Date }` (factura directa, RF-VEN-008) | `201 InvoiceOut` (`draft`, sin número) | `422` de validación como en presupuestos |
| `POST /sales/invoices/generate` | `sales.invoice.create` | `InvoiceGenerateIn` | `201 InvoiceOut[]` (un borrador por cliente si `group_by_customer`) | `409 NOTHING_TO_INVOICE`, `422 MIXED_CUSTOMERS` (si no se agrupa), `422 QUANTITY_EXCEEDS_PENDING` |
| `GET /sales/invoices/{id}` | `…view` | — | `InvoiceOut` | |
| `PATCH /sales/invoices/{id}` | `…edit` | parcial + `version` | | `409 INVOICE_IMMUTABLE` si está confirmada. En una rectificativa en borrador solo cambian cantidad y precio (≤ original): `422 CREDIT_TERMS_CHANGED` (producto, unidad, descuento, impuestos o `prices_include_tax`), `422 CREDIT_EXCEEDS_INVOICED` (precio), `422 CREDIT_LINE_WITHOUT_ORIGIN` (línea nueva), `422 CREDIT_DATE_BEFORE_ORIGINAL` |
| `DELETE /sales/invoices/{id}` | `…edit` | — | `204` (solo `draft`; libera las cantidades facturadas de pedidos y albaranes) | `409 INVOICE_IMMUTABLE` |
| `POST /sales/invoices/{id}/confirm` | `sales.invoice.approve` | `{ version }` | `InvoiceOut` (`confirmed`, `number`, instantánea, vencimientos y evento `SalesInvoiceConfirmed`) | `409 DATE_BEFORE_LAST_INVOICE`, `409 FISCAL_YEAR_CLOSED`, `409 NO_FISCAL_YEAR`, `422 EMPTY_INVOICE`, `422 QUANTITY_EXCEEDS_PENDING` |
| `POST /sales/invoices/{id}/credit-note` | `sales.invoice.create` | `{ reason: string, mode: "full"\|"partial", lines?: { invoice_line_id, quantity: Decimal, unit_price?: Decimal }[] }` | `201 InvoiceOut` (`type=credit_note`, `draft`, `rectified_invoice_id`) | `409 INVOICE_NOT_CONFIRMED`, `422 CREDIT_EXCEEDS_INVOICED` (cantidad, `unit_price` > original, o importe acumulado abonado por línea > importe original; se revalida al confirmar). Producto, descuento e impuestos se heredan de la línea original. La fecha de la rectificativa no puede ser anterior a la de la factura (`422 CREDIT_DATE_BEFORE_ORIGINAL`). Si la original ya estaba cobrada el abono queda como saldo a favor y se compensa automáticamente si después se anula el cobro |
| `GET /sales/invoices/{id}/payments` | `…view` | — | `{ payment: RelatedDocRef, amount, date }[]` | |
| `GET /sales/invoices/{id}/pdf` | `…view` | — | PDF (borrador con marca de agua "BORRADOR") | |

```ts
InvoiceGenerateIn {
  source_type: "order" | "delivery"
  source_ids: UUID[]               // pedidos confirmados o albaranes validados
  invoice_policy?: "delivered" | "ordered"   // solo si source_type=order: facturar lo entregado (por defecto) o lo pedido
  lines?: { source_line_id: UUID, quantity: Decimal }[]   // factura parcial; sin lines = todo lo pendiente
  group_by_customer: boolean       // agrupa albaranes/pedidos del mismo cliente en una factura (RF-VEN-007)
  date?: Date, series_id?: UUID
}
InvoiceOut = CommercialDocOut & {
  type: "invoice"|"credit_note", series: { id, code }, fiscal_year_code,
  rectified_invoice: RelatedDocRef|null, credit_reason: string|null,
  confirmed_at: DateTime|null,
  installments: { due_date: Date, amount: Decimal, amount_paid: Decimal }[],
  amount_paid: Decimal, amount_residual: Decimal,
  payment_status: "pending"|"partial"|"paid"|"overdue",
  lines: (DocumentLineOut & { order_line_id?, delivery_line_id? })[]
}
```

Reglas: las cantidades facturadas desde un pedido o albarán no pueden superar lo pendiente de facturar, y se recalcula al confirmar. Si la rectificativa es total, deja la factura original con `amount_residual = 0` (si no había cobros) y se registra como asignación de abono.

---

## 5. Compras (`purchasing`)

### 5.1 Órdenes de compra (RF-COM-002)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /purchases/orders` 📤 | `purchasing.order.view` | `status`, `supplier_id`, `date_from/to`, `expected_from/to`, `total_from/to`, `q` | `Page<DocListItem>` | |
| `POST /purchases/orders` | `purchasing.order.create` | `CommercialDocIn & { warehouse_id, expected_date? }` (`tax_ids` de ámbito `purchase`) | `201 PurchaseOrderOut` (`draft`, numerada) | `422 PARTNER_NOT_SUPPLIER`, `422 TAX_SCOPE_MISMATCH` |
| `GET /purchases/orders/{id}` | `…view` | — | `PurchaseOrderOut` | |
| `PATCH /purchases/orders/{id}` | `…edit` | parcial + `version` | | `409` si no es `draft` |
| `POST /purchases/orders/{id}/confirm` | `purchasing.order.approve` | `{ version }` | (`confirmed`; suma a "pendiente de recibir") | F2: `409 APPROVAL_REQUIRED` |
| `POST /purchases/orders/{id}/cancel` | `purchasing.order.cancel` | `{ version, reason }` | (`cancelled`) | `409 ORDER_HAS_RECEIPTS_OR_INVOICES` |
| `POST /purchases/orders/{id}/close` | `purchasing.order.approve` | `{ version, reason }` | (`closed`; deja de estar pendiente lo no recibido) | `409` si no está confirmada ni recibida parcialmente |
| `GET /purchases/orders/{id}/pending-lines` | `…view` | `for=receipt\|invoice` | como en ventas | |

`PurchaseOrderOut = CommercialDocOut & { warehouse, expected_date, receipt_status: "pending"|"partial"|"received", invoice_status, lines: (DocumentLineOut & { qty_received, qty_invoiced })[] }`
Estados: `draft | confirmed | received_partial | received | closed | cancelled` (`received_*` se derivan de las líneas).

### 5.2 Recepciones (RF-COM-005)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /purchases/receipts` 📤 | `purchasing.receipt.view` | `status`, `supplier_id`, `order_id`, `warehouse_id`, `date_from/to`, `uninvoiced_only`, `q` | `Page<…>` | |
| `POST /purchases/receipts` | `purchasing.receipt.create` | `{ order_id, warehouse_id?, date, supplier_delivery_note?: string, lines?: { order_line_id, quantity }[] }` | `201 ReceiptOut` (`draft`) | `409 ORDER_NOT_CONFIRMED`, `422 QUANTITY_EXCEEDS_PENDING` |
| `GET /purchases/receipts/{id}` | `…view` | — | `ReceiptOut` | |
| `PATCH /purchases/receipts/{id}` | `…edit` | `{ version, date?, supplier_delivery_note?, lines? }` | | |
| `POST /purchases/receipts/{id}/validate` | `purchasing.receipt.approve` | `{ version }` | `ReceiptOut` (`validated`): movimientos `purchase_in`, recálculo del coste medio y `qty_received` | `422 QUANTITY_EXCEEDS_PENDING` |
| `POST /purchases/receipts/{id}/cancel` | `purchasing.receipt.cancel` | `{ version }` | | `409` si ya está validada |

`ReceiptOut { id, number, status, date, order: RelatedDocRef, partner: PartnerSnapshot, warehouse, supplier_delivery_note, lines: { id, order_line_id, product, description, quantity, uom, unit_cost: Decimal /* moneda base, unidad base */ }[], related, version, ...AuditStamp }`
Nota sobre permisos: Almacén necesita `purchasing.receipt.*` para registrar recepciones. Esto concreta la matriz de requisitos ("Compras: L" para Almacén, pero el flujo 6.2.4 le asigna la recepción). Ver ADR-008.

### 5.3 Facturas de proveedor (RF-COM-006/008/011)

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /purchases/invoices` 📤 | `purchasing.invoice.view` | `status`, `payment_status` (con `overdue`), `supplier_id`, `date_from/to`, `due_from/to`, `total_from/to`, `q` (número interno o del proveedor) | `Page<DocListItem & { supplier_invoice_number }>` | |
| `POST /purchases/invoices` | `purchasing.invoice.create` | `CommercialDocIn & { supplier_invoice_number: string, due_dates_override?: { due_date, amount }[] }` | `201 SupplierInvoiceOut` (`draft`) | `409 DUPLICATE_SUPPLIER_INVOICE` (aviso temprano), `422` de validación |
| `POST /purchases/invoices/generate` | `purchasing.invoice.create` | `{ source_type: "order"\|"receipt", source_ids, lines?: { source_line_id, quantity }[], supplier_invoice_number, date }` | `201 SupplierInvoiceOut` | `409 NOTHING_TO_INVOICE`, `422 MIXED_SUPPLIERS` |
| `GET /purchases/invoices/{id}` | `…view` | — | `SupplierInvoiceOut` | |
| `PATCH /purchases/invoices/{id}` | `…edit` | parcial + `version` | | `409` si no es `draft` |
| `DELETE /purchases/invoices/{id}` | `…edit` | — | `204` (solo `draft`) | |
| `POST /purchases/invoices/{id}/confirm` | `purchasing.invoice.approve` | `{ version }` | (`confirmed`, número interno, vencimientos y evento `SupplierInvoiceConfirmed`) | `409 DUPLICATE_SUPPLIER_INVOICE` (garantizado con un índice único), `409 NO_FISCAL_YEAR` |
| `POST /purchases/invoices/{id}/cancel` | `purchasing.invoice.cancel` | `{ version, reason }` | (`cancelled`, evento `SupplierInvoiceCancelled`) | `409 INVOICE_HAS_PAYMENTS` |

`SupplierInvoiceOut = InvoiceOut sin type/rectified + { supplier_invoice_number, internal_number }`. En F2 se añade `three_way_warnings: { line_id, kind: "qty"|"price", ordered, received, invoiced, tolerance }[]`.

---

## 6. Tesorería mínima (`treasury`, F1)

Cubre RF-VEN-015 y RF-COM-011 (estado de cobro y pago). En F2 se añaden `bank_account_id`, asientos, anticipos y conciliación.

| Método y ruta | Permiso | Request | Response | Errores |
|---|---|---|---|---|
| `GET /treasury/payments` 📤 | `treasury.payment.view` (*) | `direction`, `partner_id`, `status`, `method_id`, `date_from/to`, `amount_from/to`, `q` | `Page<PaymentListItem>` | |
| `POST /treasury/payments` | `treasury.payment.create` (*) | `PaymentIn` | `201 PaymentOut` (`posted`, numerado, evento `PaymentPosted`) | `409 AMOUNT_EXCEEDS_RESIDUAL`, `422 ALLOCATION_SUM_MISMATCH`, `422 PARTNER_MISMATCH`, `422 CURRENCY_MISMATCH`, `409 INVOICE_NOT_CONFIRMED` |
| `GET /treasury/payments/{id}` | `…view` | — | `PaymentOut` | |
| `POST /treasury/payments/{id}/cancel` | `treasury.payment.cancel` | `{ version, reason }` | (`cancelled`; reabre el pendiente de las facturas; evento `PaymentCancelled`) | `409 INVALID_STATE_TRANSITION` |
| `GET /treasury/open-items` | `treasury.payment.view` | `direction`, `partner_id` (obligatorio) | `{ document: RelatedDocRef, due_date, total, residual }[]` (para el formulario de cobro) | |

```ts
PaymentIn { direction: "inbound"|"outbound", partner_id, date, amount: Decimal /* > 0 */,
            currency_code?, payment_method_id, reference?: string, notes?,
            allocations: { document_type: "sales_invoice"|"supplier_invoice", document_id: UUID, amount: Decimal }[] }
            // F1: Σ allocations = amount (sin anticipos); cada amount ≤ residual del documento
PaymentOut { id, number, direction, status, date, partner: { id, code, name }, amount, currency_code,
             payment_method: { id, name }, reference, allocations: { document: RelatedDocRef, amount }[], version, ...AuditStamp }
```
(*) Permisos por defecto: `treasury.payment.*` lo tienen Admin y Contabilidad (según la matriz). Ventas registra cobros (`direction=inbound`) y Compras registra pagos (`outbound`): el servicio comprueba `treasury.payment.create_inbound` / `create_outbound`. Decidido el 2026-12-08 (RC-14, ADR-019).

---

## 7. Informes y dashboard (`reporting`)

| Método y ruta | Permiso | Request | Response |
|---|---|---|---|
| `GET /dashboard` | `reporting.dashboard.view` (cada KPI, además, filtrado por su permiso) | — | `{ kpis: KpiOut[] }` |
| `GET /reports/sales` 📤 (también `export?format=csv`) | `reporting.sales.view` | `group_by: customer\|product\|category\|salesperson`, `date_from`, `date_to` (obligatorios, máx. 366 días), `customer_id?`, `category_id?`, `salesperson_id?`, `include_credit_notes` (por defecto `true`, restan) | `{ rows: { key_id, key_code, key_name, quantity?: Decimal, invoice_count: int, net_amount: Decimal }[], totals: { net_amount, invoice_count }, currency_code, generated_at }` |

```ts
KpiOut { key: "sales_month" | "overdue_receivables" | "orders_pending_delivery" | "products_below_min",
         value: Decimal, previous_value?: Decimal, unit: "currency"|"count", currency_code?,
         computed_at: DateTime, definition_key: string /* i18n de la definición (tooltip) */,
         link?: string /* ruta del listado filtrado */ }
```
- `sales_month`: suma de bases de facturas y rectificativas confirmadas del mes en curso frente al mes anterior (permiso `sales.invoice.view`).
- `overdue_receivables`: Σ `amount_residual` de facturas de venta con `payment_status = overdue` (`sales.invoice.view`).
- `overdue_receivables`: suma del `amount_residual` de los **vencimientos vencidos** (no del pendiente de la factura entera), igual que el resumen del cliente y la antigüedad de saldos.
- `orders_pending_delivery`: número de pedidos `confirmed` con `delivery_status ≠ delivered` (`sales.order.view` o `inventory.stock.view`).
- `products_below_min`: el stock mínimo (RF-INV-011) llega en F2. Mientras tanto, en F1 cuenta los productos almacenables activos con disponible ≤ 0 en algún almacén (`definition_key = kpi.products_without_stock`). En F2 pasa a "disponible < mínimo" según las reglas de reposición (`inventory.stock.view`). Decisión para el usuario (ver ADR-021).

Ventas por vendedor = `salesperson_id` de la factura.

---

## 8. Fases posteriores (resumen de endpoints)

### Fase 2
- **Core**: `GET/POST /companies`, `PATCH /companies/{id}` (multiempresa con interfaz); `POST /attachments` (multipart), `GET /attachments?entity_type&entity_id`, `GET /attachments/{id}/download`, `DELETE /attachments/{id}`; `POST /imports/{entity}` (CSV → job) + `GET /imports/{job_id}` (informe de errores por fila); `GET /jobs/{id}`; `GET /approvals`, `POST /approvals/{id}/approve|reject`.
- **Maestros**: `/pricelists` CRUD + `/pricelists/{id}/items`; `/products/{id}/suppliers` CRUD; `GET /pricing/quote-price?product_id&customer_id&date&quantity`.
- **Ventas**: `/sales/returns` (+ `/validate`, generación de rectificativa con reingreso opcional); `global_discount_percent` en documentos; multimoneda; aprobación por límite de crédito.
- **Compras**: `/purchases/requests` (+ `/submit`, `/approve`, `/reject`); `POST /purchases/orders/from-requests`, `POST /purchases/orders/from-reorder`; `/purchases/returns`; `GET /purchases/orders/{id}/pdf`; tolerancias de tres vías en ajustes.
- **Inventario**: `/inventory/locations` (árbol); `/inventory/transfers` (+ `/ship`, `/receive`); `/inventory/reorder-rules`; `GET /inventory/valuation?date&warehouse_id` 📤.
- **Contabilidad**: `/accounting/accounts` (árbol, `POST /accounting/accounts/import-template`); `/accounting/fiscal-years/{id}/periods` (+ `/close`, `/reopen`); `/accounting/journals`; `/accounting/entries` (+ `/post`, `/reverse`); `/accounting/mappings`; `GET /accounting/reports/journal|ledger|trial-balance|balance-sheet|profit-loss|tax-summary` 📤; `POST /accounting/backfill`.
- **Tesorería**: `/treasury/bank-accounts`; `POST /treasury/statements/import` (CSV + mapeo), `/treasury/statements/{id}/lines`, `POST /treasury/reconciliations` (+ `GET /treasury/reconciliations/suggestions`); `GET /treasury/due-items` 📤; `GET /treasury/aging?direction` 📤; anticipos en `PaymentIn` (`is_advance`).
- **Informes**: `GET /reports/purchases`, `GET /reports/stock-valuation`, KPIs financieros en `/dashboard`, `?format=pdf` en exportaciones.

### Fase 3
- **Core**: `POST /auth/2fa/setup|verify|disable`, `POST /auth/login/2fa`; `/notifications` (+ `/read`); `GET /search?q=`; `POST /{doc}/{id}/send-email`.
- **Inventario**: `/inventory/physical-counts` (+ `/count-lines`, `/generate-adjustment`).
- **Contabilidad**: `POST /accounting/fiscal-years/{id}/close` (regularización y apertura); configuración de asientos de inventario.
- **Tesorería**: `GET /treasury/forecast?days=90`.
- **RRHH**: `/hr/employees` (+ `/sensitive`), `/hr/departments`, `/hr/absence-types`, `/hr/absence-allocations`, `/hr/absence-requests` (+ `/approve|reject`), `GET /hr/absence-calendar`, `/hr/payroll-concepts`, `/hr/payslips` (+ `/validate`, `/mark-paid`, `/pdf`), `GET /me/employee|absences|payslips` (autoservicio).
- **CRM**: `/crm/leads` (+ `/convert`), `/crm/opportunities` (+ `/move-stage`, `/create-quote`, `/win|lose`), `/crm/stages`, `/crm/activities` (+ `/complete`), `GET /crm/my-activities`, `GET /reports/pipeline`.
- **Informes**: `GET /reports/margins`.

### Fase 4
- `/projects` (+ `/tasks`, `/timesheets`, `POST /projects/{id}/invoice`, `GET /projects/{id}/profitability`); lotes y series (`/inventory/lots`, `/inventory/serials`, campos `lot_id/serial` en líneas de movimiento); variantes (`/product-attributes`, `/products/{id}/variants`); `/sales/recurring-invoices`; `/hr/attendance`; `/reports/saved`.
