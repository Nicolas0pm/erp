-- =============================================================================
-- ERP PyME - datos de demostracion (SOLO datos ficticios)
-- Requiere db/schema.sql aplicado sobre una BD vacia. Ejecutar con psql.
--
-- Escenario (fecha "hoy" de referencia: 2026-12-08):
--   Empresa 1 "Demo Iberica S.L.": 8 usuarios/roles, catalogo, 2 almacenes, ciclo de
--   compra (OC -> recepciones -> factura de proveedor -> pago parcial), ciclo de venta
--   (presupuesto -> pedido con reserva -> albaran parcial -> factura -> cobro parcial),
--   facturas vencidas, una rectificativa, ajustes de inventario, eventos y auditoria.
--   Empresa 2 "Ejemplo Norte S.A.": datos minimos para probar el aislamiento.
--
-- Los hashes de contrasena son FICTICIOS y no corresponden a ninguna clave: para entrar
-- hay que fijar una contrasena con la herramienta del backend (comando de administracion).
-- =============================================================================
\set ON_ERROR_STOP on

begin;

-- IDs deterministas (no UUIDv7: solo para la demo) y ayudas temporales de sesion
create function pg_temp.sid(k text, n integer) returns uuid
language sql immutable as $$ select md5(k || ':' || n::text)::uuid $$;

create function pg_temp.nn(c uuid, t text, d date, enf boolean default false)
returns table (o_series uuid, o_fy uuid, o_seq bigint, o_number text)
language plpgsql as $$
declare
  v_s uuid;
  v_f uuid;
  r   record;
begin
  select s.id into v_s from document_series s where s.company_id = c and s.document_type = t;
  select f.id into v_f from fiscal_years f where f.company_id = c and d between f.start_date and f.end_date;
  select * into r from fn_next_document_number(c, v_s, v_f, d, enf);
  o_series := v_s; o_fy := v_f; o_seq := r.o_seq; o_number := r.o_number;
  return next;
end $$;

create function pg_temp.snap(pid uuid) returns jsonb
language sql stable as $$
  select jsonb_build_object('name', p.name, 'tax_id', p.tax_id, 'street', a.street,
                            'city', a.city, 'postal_code', a.postal_code, 'country_code', a.country_code)
    from partners p
    left join partner_addresses a on a.partner_id = p.id and a.type = 'billing' and a.is_default
   where p.id = pid
$$;

select pg_temp.sid('co', 1) as c1, pg_temp.sid('co', 2) as c2,
       pg_temp.sid('user', 1) as u1, pg_temp.sid('user', 2) as u2, pg_temp.sid('user', 3) as u3,
       pg_temp.sid('user', 4) as u4, pg_temp.sid('user', 5) as u5, pg_temp.sid('user', 6) as u6,
       pg_temp.sid('wh', 1) as wh1, pg_temp.sid('wh', 2) as wh2, pg_temp.sid('wh', 3) as wh3,
       pg_temp.sid('pt', 1) as pt1, pg_temp.sid('pt', 2) as pt2, pg_temp.sid('pt', 3) as pt3,
       pg_temp.sid('pm', 1) as pm1, pg_temp.sid('pm', 2) as pm2, pg_temp.sid('pm', 3) as pm3,
       pg_temp.sid('tax', 1) as t1, pg_temp.sid('tax', 6) as t6,
       pg_temp.sid('partner', 1) as p1, pg_temp.sid('partner', 2) as p2, pg_temp.sid('partner', 3) as p3,
       pg_temp.sid('partner', 4) as p4, pg_temp.sid('partner', 5) as p5,
       pg_temp.sid('prod', 1) as pr1, pg_temp.sid('prod', 2) as pr2, pg_temp.sid('prod', 3) as pr3,
       pg_temp.sid('prod', 4) as pr4, pg_temp.sid('prod', 5) as pr5, pg_temp.sid('prod', 6) as pr6,
       pg_temp.sid('uom', 1) as ud, pg_temp.sid('uom', 5) as hora \gset

-- -----------------------------------------------------------------------------
-- Catalogos globales
-- -----------------------------------------------------------------------------
insert into currencies (code, name, symbol, decimals) values
  ('EUR', 'Euro', 'EUR', 2), ('USD', 'Dolar estadounidense', 'USD', 2), ('GBP', 'Libra esterlina', 'GBP', 2);

insert into permissions (code, module, resource, action, label_key)
select v.m || '.' || v.r || '.' || a.act, v.m, v.r, a.act, 'perm.' || v.m || '.' || v.r || '.' || a.act
  from (values
    ('core', 'user', array['view','create','edit','export']),
    ('core', 'role', array['view','create','edit']),
    ('core', 'company', array['view','create','edit']),
    ('core', 'audit', array['view','export']),
    ('masterdata', 'customer', array['view','create','edit','export']),
    ('masterdata', 'supplier', array['view','create','edit','export']),
    ('masterdata', 'product', array['view','create','edit','export','view_cost']),
    ('masterdata', 'category', array['view','create','edit']),
    ('masterdata', 'uom', array['view','create','edit']),
    ('masterdata', 'tax', array['view','create','edit']),
    ('masterdata', 'currency', array['view','edit']),
    ('masterdata', 'payment_term', array['view','create','edit']),
    ('masterdata', 'payment_method', array['view','create','edit']),
    ('inventory', 'warehouse', array['view','create','edit']),
    ('inventory', 'stock', array['view','approve','export']),
    ('inventory', 'adjustment', array['view','create','edit','approve','cancel','export']),
    ('sales', 'quote', array['view','create','edit','approve','cancel','export']),
    ('sales', 'order', array['view','create','edit','approve','cancel','export']),
    ('sales', 'delivery', array['view','create','edit','approve','cancel','export']),
    ('sales', 'invoice', array['view','create','edit','approve','cancel','export']),
    ('purchasing', 'order', array['view','create','edit','approve','cancel','export']),
    ('purchasing', 'receipt', array['view','create','edit','approve','cancel','export']),
    ('purchasing', 'invoice', array['view','create','edit','approve','cancel','export']),
    ('treasury', 'payment', array['view','create','create_inbound','create_outbound','cancel','export']),
    ('reporting', 'sales', array['view']),
    ('reporting', 'purchases', array['view']),
    ('reporting', 'stock', array['view']),
    ('reporting', 'dashboard', array['view'])
  ) as v(m, r, acts)
  cross join lateral unnest(v.acts) as a(act);

-- -----------------------------------------------------------------------------
-- Usuarios (hash ficticio) y empresas
-- -----------------------------------------------------------------------------
insert into users (id, email, name, password_hash) values
  (:'u1'::uuid, 'admin@demo.erp.local',        'Alicia Admin',        '$argon2id$v=19$m=65536,t=3,p=4$REVNTy1ISUFTSC1OTy1WQUxJRA$ZmljdGljaW8tbm8tdmFsaWRvLXBhcmEtbG9naW4tZGVtbw'),
  (:'u2'::uuid, 'gerente@demo.erp.local',      'Gonzalo Gerente',     '$argon2id$v=19$m=65536,t=3,p=4$REVNTy1ISUFTSC1OTy1WQUxJRA$ZmljdGljaW8tbm8tdmFsaWRvLXBhcmEtbG9naW4tZGVtbw'),
  (:'u3'::uuid, 'ventas@demo.erp.local',       'Valeria Ventas',      '$argon2id$v=19$m=65536,t=3,p=4$REVNTy1ISUFTSC1OTy1WQUxJRA$ZmljdGljaW8tbm8tdmFsaWRvLXBhcmEtbG9naW4tZGVtbw'),
  (:'u4'::uuid, 'compras@demo.erp.local',      'Carlos Compras',      '$argon2id$v=19$m=65536,t=3,p=4$REVNTy1ISUFTSC1OTy1WQUxJRA$ZmljdGljaW8tbm8tdmFsaWRvLXBhcmEtbG9naW4tZGVtbw'),
  (:'u5'::uuid, 'almacen@demo.erp.local',      'Alberto Almacen',     '$argon2id$v=19$m=65536,t=3,p=4$REVNTy1ISUFTSC1OTy1WQUxJRA$ZmljdGljaW8tbm8tdmFsaWRvLXBhcmEtbG9naW4tZGVtbw'),
  (:'u6'::uuid, 'contabilidad@demo.erp.local', 'Constanza Contable',  '$argon2id$v=19$m=65536,t=3,p=4$REVNTy1ISUFTSC1OTy1WQUxJRA$ZmljdGljaW8tbm8tdmFsaWRvLXBhcmEtbG9naW4tZGVtbw'),
  (pg_temp.sid('user', 7), 'rrhh@demo.erp.local',     'Rosa RRHH',     '$argon2id$v=19$m=65536,t=3,p=4$REVNTy1ISUFTSC1OTy1WQUxJRA$ZmljdGljaW8tbm8tdmFsaWRvLXBhcmEtbG9naW4tZGVtbw'),
  (pg_temp.sid('user', 8), 'empleado@demo.erp.local', 'Emilio Empleado', '$argon2id$v=19$m=65536,t=3,p=4$REVNTy1ISUFTSC1OTy1WQUxJRA$ZmljdGljaW8tbm8tdmFsaWRvLXBhcmEtbG9naW4tZGVtbw');

insert into companies (id, legal_name, trade_name, tax_id, street, city, postal_code, province, country_code,
                       email, phone, base_currency_code, timezone, locale) values
  (:'c1'::uuid, 'Demo Iberica S.L.', 'Demo Iberica', 'B00000001', 'Calle Ficticia 1', 'Madrid', '28001', 'Madrid', 'ES',
   'info@demo.erp.local', '+34 910 000 001', 'EUR', 'Europe/Madrid', 'es-ES'),
  (:'c2'::uuid, 'Ejemplo Norte S.A.', 'Ejemplo Norte', 'A00000002', 'Avenida Inventada 2', 'Bilbao', '48001', 'Bizkaia', 'ES',
   'info@norte.erp.local', '+34 944 000 002', 'EUR', 'Europe/Madrid', 'es-ES');

insert into company_currencies (company_id, currency_code) values
  (:'c1'::uuid, 'EUR'), (:'c1'::uuid, 'USD'), (:'c2'::uuid, 'EUR');
insert into exchange_rates (company_id, currency_code, rate_date, rate) values
  (:'c1'::uuid, 'USD', date '2026-12-01', 0.945000);

insert into fiscal_years (company_id, code, start_date, end_date, status)
select c.id, v.code, v.s::date, v.e::date, v.st
  from companies c
  cross join (values ('2025', '2025-01-01', '2025-12-31', 'closed'),
                     ('2026', '2026-01-01', '2026-12-31', 'open')) v(code, s, e, st);

insert into document_series (company_id, document_type, code, prefix, padding, is_default)
select c.id, v.t, v.p, v.p, 4, true
  from companies c
  cross join (values ('sales_quote', 'PRE'), ('sales_order', 'PED'), ('sales_delivery', 'ALB'),
                     ('sales_invoice', 'FV'), ('sales_credit_note', 'FR'), ('purchase_order', 'OC'),
                     ('purchase_receipt', 'REC'), ('supplier_invoice', 'FP'),
                     ('inventory_adjustment', 'AJ'), ('payment_in', 'CO'), ('payment_out', 'PG')) v(t, p);

-- Roles por empresa (los 8 predefinidos en la empresa 1; Admin y Gerente en la 2)
insert into roles (id, company_id, name, description, is_system) values
  (pg_temp.sid('role', 1), :'c1'::uuid, 'Admin',        'Acceso total', true),
  (pg_temp.sid('role', 2), :'c1'::uuid, 'Gerente',      'Vision global y aprobaciones', true),
  (pg_temp.sid('role', 3), :'c1'::uuid, 'Ventas',       'Ciclo de venta', true),
  (pg_temp.sid('role', 4), :'c1'::uuid, 'Compras',      'Ciclo de compra', true),
  (pg_temp.sid('role', 5), :'c1'::uuid, 'Almacén',      'Stock, recepciones y entregas', true),
  (pg_temp.sid('role', 6), :'c1'::uuid, 'Contabilidad', 'Impuestos y tesoreria', true),
  (pg_temp.sid('role', 7), :'c1'::uuid, 'RRHH',         'Fase 3', true),
  (pg_temp.sid('role', 8), :'c1'::uuid, 'Empleado',     'Fase 3', true),
  (pg_temp.sid('role', 11), :'c2'::uuid, 'Admin',       'Acceso total', true),
  (pg_temp.sid('role', 12), :'c2'::uuid, 'Gerente',     'Vision global y aprobaciones', true);

insert into role_permissions (company_id, role_id, permission_code)
select distinct r.company_id, r.id, p.code
  from roles r
  join (values
    ('Admin', '%'),
    ('Gerente', '%.%.view'), ('Gerente', 'sales.%'), ('Gerente', 'purchasing.%'),
    ('Gerente', 'inventory.adjustment.approve'), ('Gerente', 'masterdata.product.view_cost'),
    ('Gerente', 'reporting.%'),
    ('Ventas', 'masterdata.customer.%'), ('Ventas', 'masterdata.%.view'), ('Ventas', 'sales.%'),
    ('Ventas', 'inventory.stock.view'), ('Ventas', 'inventory.warehouse.view'), ('Ventas', 'treasury.payment.view'),
    ('Ventas', 'treasury.payment.create'), ('Ventas', 'treasury.payment.create_inbound'),
    ('Ventas', 'reporting.sales.view'), ('Ventas', 'reporting.dashboard.view'),
    ('Compras', 'masterdata.supplier.%'), ('Compras', 'masterdata.%.view'),
    ('Compras', 'masterdata.product.create'), ('Compras', 'masterdata.product.edit'),
    ('Compras', 'masterdata.product.view_cost'), ('Compras', 'masterdata.category.%'),
    ('Compras', 'purchasing.%'), ('Compras', 'inventory.stock.view'), ('Compras', 'inventory.warehouse.view'),
    ('Compras', 'treasury.payment.view'), ('Compras', 'treasury.payment.create'),
    ('Compras', 'treasury.payment.create_outbound'),
    ('Compras', 'reporting.purchases.view'), ('Compras', 'reporting.dashboard.view'),
    ('Almacén', 'masterdata.product.%'), ('Almacén', 'masterdata.category.%'), ('Almacén', 'masterdata.%.view'),
    ('Almacén', 'inventory.%'), ('Almacén', 'sales.delivery.%'), ('Almacén', 'sales.%.view'),
    ('Almacén', 'purchasing.receipt.%'), ('Almacén', 'purchasing.%.view'),
    ('Almacén', 'reporting.stock.view'), ('Almacén', 'reporting.dashboard.view'),
    ('Contabilidad', 'masterdata.%.view'), ('Contabilidad', 'masterdata.tax.%'),
    ('Contabilidad', 'masterdata.currency.%'), ('Contabilidad', 'masterdata.uom.%'),
    ('Contabilidad', 'masterdata.product.view_cost'),
    ('Contabilidad', 'sales.%.view'), ('Contabilidad', 'sales.invoice.export'),
    ('Contabilidad', 'purchasing.%.view'), ('Contabilidad', 'inventory.%.view'),
    ('Contabilidad', 'treasury.%'), ('Contabilidad', 'reporting.%'),
    -- RC-13: el dashboard (reporting.dashboard.view) lo ven todos los roles salvo Empleado (01 §3: "—")
    ('RRHH', 'reporting.dashboard.view')
  ) m(role_name, pat) on m.role_name = r.name
  join permissions p on p.code like m.pat;

insert into user_company_memberships (id, company_id, user_id, is_default) values
  (pg_temp.sid('mem', 1), :'c1'::uuid, :'u1'::uuid, true),
  (pg_temp.sid('mem', 2), :'c1'::uuid, :'u2'::uuid, true),
  (pg_temp.sid('mem', 3), :'c1'::uuid, :'u3'::uuid, true),
  (pg_temp.sid('mem', 4), :'c1'::uuid, :'u4'::uuid, true),
  (pg_temp.sid('mem', 5), :'c1'::uuid, :'u5'::uuid, true),
  (pg_temp.sid('mem', 6), :'c1'::uuid, :'u6'::uuid, true),
  (pg_temp.sid('mem', 7), :'c1'::uuid, pg_temp.sid('user', 7), true),
  (pg_temp.sid('mem', 8), :'c1'::uuid, pg_temp.sid('user', 8), true),
  (pg_temp.sid('mem', 21), :'c2'::uuid, :'u1'::uuid, false),   -- el admin tambien opera en la empresa 2
  (pg_temp.sid('mem', 22), :'c2'::uuid, :'u2'::uuid, false);

insert into membership_roles (company_id, membership_id, role_id)
select :'c1'::uuid, pg_temp.sid('mem', n), pg_temp.sid('role', n) from generate_series(1, 8) n;
insert into membership_roles (company_id, membership_id, role_id) values
  (:'c2'::uuid, pg_temp.sid('mem', 21), pg_temp.sid('role', 11)),
  (:'c2'::uuid, pg_temp.sid('mem', 22), pg_temp.sid('role', 12));

-- -----------------------------------------------------------------------------
-- Maestros empresa 1
-- -----------------------------------------------------------------------------
insert into taxes (id, company_id, name, rate, scope, ledger_account_code) values
  (pg_temp.sid('tax', 1), :'c1'::uuid, 'IVA 21%', 21, 'sale', '477'),
  (pg_temp.sid('tax', 2), :'c1'::uuid, 'IVA 10%', 10, 'sale', '477'),
  (pg_temp.sid('tax', 3), :'c1'::uuid, 'IVA 4%', 4, 'sale', '477'),
  (pg_temp.sid('tax', 4), :'c1'::uuid, 'IVA 0%', 0, 'sale', '477'),
  (pg_temp.sid('tax', 5), :'c1'::uuid, 'Recargo de equivalencia 5,2%', 5.2, 'sale', '477'),
  (pg_temp.sid('tax', 6), :'c1'::uuid, 'IVA soportado 21%', 21, 'purchase', '472'),
  (pg_temp.sid('tax', 7), :'c1'::uuid, 'IVA soportado 10%', 10, 'purchase', '472'),
  (pg_temp.sid('tax', 8), :'c1'::uuid, 'IVA soportado 4%', 4, 'purchase', '472'),
  (pg_temp.sid('tax', 9), :'c1'::uuid, 'Retencion IRPF 15%', -15, 'purchase', '4751');

insert into uom_categories (id, company_id, name) values
  (pg_temp.sid('uomcat', 1), :'c1'::uuid, 'Unidad'),
  (pg_temp.sid('uomcat', 2), :'c1'::uuid, 'Peso'),
  (pg_temp.sid('uomcat', 3), :'c1'::uuid, 'Tiempo');
insert into uoms (id, company_id, category_id, code, name, ratio, rounding, is_reference) values
  (pg_temp.sid('uom', 1), :'c1'::uuid, pg_temp.sid('uomcat', 1), 'UD',  'Unidad', 1, 1, true),
  (pg_temp.sid('uom', 2), :'c1'::uuid, pg_temp.sid('uomcat', 1), 'DOC', 'Docena', 12, 1, false),
  (pg_temp.sid('uom', 3), :'c1'::uuid, pg_temp.sid('uomcat', 2), 'KG',  'Kilogramo', 1, 0.001, true),
  (pg_temp.sid('uom', 4), :'c1'::uuid, pg_temp.sid('uomcat', 2), 'G',   'Gramo', 0.001, 1, false),
  (pg_temp.sid('uom', 5), :'c1'::uuid, pg_temp.sid('uomcat', 3), 'H',   'Hora', 1, 0.25, true);

insert into payment_terms (id, company_id, name) values
  (pg_temp.sid('pt', 1), :'c1'::uuid, 'Contado'),
  (pg_temp.sid('pt', 2), :'c1'::uuid, '30 dias'),
  (pg_temp.sid('pt', 3), :'c1'::uuid, '30/60 dias');
insert into payment_term_lines (company_id, payment_term_id, seq, percentage, days) values
  (:'c1'::uuid, pg_temp.sid('pt', 1), 1, 100, 0),
  (:'c1'::uuid, pg_temp.sid('pt', 2), 1, 100, 30),
  (:'c1'::uuid, pg_temp.sid('pt', 3), 1, 50, 30),
  (:'c1'::uuid, pg_temp.sid('pt', 3), 2, 50, 60);
insert into payment_methods (id, company_id, code, name, kind) values
  (pg_temp.sid('pm', 1), :'c1'::uuid, 'EFE', 'Efectivo', 'cash'),
  (pg_temp.sid('pm', 2), :'c1'::uuid, 'TRF', 'Transferencia', 'transfer'),
  (pg_temp.sid('pm', 3), :'c1'::uuid, 'TAR', 'Tarjeta', 'card');

insert into warehouses (id, company_id, code, name, street, city, postal_code, province, country_code) values
  (pg_temp.sid('wh', 1), :'c1'::uuid, 'CEN', 'Almacen Central', 'Poligono Industrial 5', 'Madrid', '28001', 'Madrid', 'ES'),
  (pg_temp.sid('wh', 2), :'c1'::uuid, 'TIE', 'Tienda Barcelona', 'Carrer Inventat 7', 'Barcelona', '08001', 'Barcelona', 'ES');

-- tax_id_uniqueness = 'block': el indice unico parcial (R-14) queda activo en la empresa 1
insert into company_settings (company_id, default_prices_include_tax, tax_id_uniqueness,
                              default_warehouse_id, default_payment_term_id) values
  (:'c1'::uuid, false, 'block', :'wh1'::uuid, :'pt2'::uuid),
  (:'c2'::uuid, false, 'warn', null, null);

insert into partners (id, company_id, code, name, trade_name, tax_id, is_customer, is_supplier, email, phone,
                      customer_payment_term_id, customer_payment_method_id,
                      supplier_payment_term_id, supplier_payment_method_id, credit_limit, salesperson_id) values
  (pg_temp.sid('partner', 1), :'c1'::uuid, 'C-00001', 'Oficinas Mediterraneo S.L.', 'Oficinas Med', 'B12345678', true, false,
   'compras@oficinasmed.example', '+34 960 111 111', :'pt2'::uuid, :'pm2'::uuid, null, null, 20000.00, :'u3'::uuid),
  (pg_temp.sid('partner', 2), :'c1'::uuid, 'C-00002', 'Clinica Dental Sol S.L.', null, 'B23456789', true, false,
   'admin@clinicasol.example', '+34 950 222 222', :'pt2'::uuid, :'pm2'::uuid, null, null, 5000.00, :'u3'::uuid),
  (pg_temp.sid('partner', 3), :'c1'::uuid, 'C-00003', 'Ana Ruiz Perez', null, '12345678Z', true, false,
   'ana.ruiz@example.com', '+34 600 333 333', :'pt1'::uuid, :'pm1'::uuid, null, null, 0, :'u3'::uuid),
  (pg_temp.sid('partner', 4), :'c1'::uuid, 'P-00001', 'Distribuciones Tech S.L.', 'DisTech', 'B34567890', false, true,
   'pedidos@distech.example', '+34 910 444 444', null, null, :'pt2'::uuid, :'pm2'::uuid, null, null),
  (pg_temp.sid('partner', 5), :'c1'::uuid, 'P-00002', 'Papeleria Mayorista S.A.', null, 'A45678901', false, true,
   'ventas@papelmayor.example', '+34 910 555 555', null, null, :'pt3'::uuid, :'pm2'::uuid, null, null),
  (pg_temp.sid('partner', 6), :'c1'::uuid, 'T-00001', 'Tecnoservicios Iberica S.A.', null, 'A56789012', true, true,
   'info@tecnoserv.example', '+34 910 666 666', :'pt2'::uuid, :'pm2'::uuid, :'pt2'::uuid, :'pm2'::uuid, 10000.00, :'u3'::uuid);

insert into partner_addresses (id, company_id, partner_id, type, label, street, city, postal_code, province, country_code, is_default)
select pg_temp.sid('addr', n * 10 + 1), :'c1'::uuid, pg_temp.sid('partner', n), 'billing', 'Fiscal',
       'Calle Ficticia ' || (n * 10), 'Madrid', '2800' || n, 'Madrid', 'ES', true
  from generate_series(1, 6) n;
insert into partner_addresses (id, company_id, partner_id, type, label, street, city, postal_code, province, country_code, is_default)
values (pg_temp.sid('addr', 12), :'c1'::uuid, pg_temp.sid('partner', 1), 'delivery', 'Almacen cliente',
        'Poligono Sur 3', 'Valencia', '46001', 'Valencia', 'ES', true);
insert into partner_contacts (company_id, partner_id, name, role, email, phone, is_primary) values
  (:'c1'::uuid, :'p1'::uuid, 'Marta Lopez', 'Compras', 'marta@oficinasmed.example', '+34 960 111 112', true),
  (:'c1'::uuid, :'p4'::uuid, 'Jorge Vidal', 'Comercial', 'jorge@distech.example', '+34 910 444 445', true);
insert into partner_bank_accounts (company_id, partner_id, iban, bic, holder, is_default) values
  (:'c1'::uuid, :'p4'::uuid, 'ES9121000418450200051332', 'CAIXESBBXXX', 'Distribuciones Tech S.L.', true);

insert into product_categories (id, company_id, parent_id, name, path, depth) values
  (pg_temp.sid('cat', 1), :'c1'::uuid, null, 'Informatica', '/' || pg_temp.sid('cat', 1)::text || '/', 1),
  (pg_temp.sid('cat', 2), :'c1'::uuid, pg_temp.sid('cat', 1), 'Perifericos',
     '/' || pg_temp.sid('cat', 1)::text || '/' || pg_temp.sid('cat', 2)::text || '/', 2),
  (pg_temp.sid('cat', 3), :'c1'::uuid, null, 'Oficina', '/' || pg_temp.sid('cat', 3)::text || '/', 1),
  (pg_temp.sid('cat', 4), :'c1'::uuid, null, 'Servicios', '/' || pg_temp.sid('cat', 4)::text || '/', 1);

insert into products (id, company_id, sku, name, description, type, category_id, uom_id, sale_price, standard_cost, barcode) values
  (pg_temp.sid('prod', 1), :'c1'::uuid, 'LAP-001', 'Portatil 14 pulgadas', 'Portatil 14", 16 GB RAM', 'storable', pg_temp.sid('cat', 1), :'ud'::uuid, 749.00, 520.00, '8400000000017'),
  (pg_temp.sid('prod', 2), :'c1'::uuid, 'MON-001', 'Monitor 24 pulgadas', 'Monitor IPS Full HD', 'storable', pg_temp.sid('cat', 1), :'ud'::uuid, 159.00, 105.00, '8400000000024'),
  (pg_temp.sid('prod', 3), :'c1'::uuid, 'TEC-001', 'Teclado mecanico', null, 'storable', pg_temp.sid('cat', 2), :'ud'::uuid, 49.90, 28.00, '8400000000031'),
  (pg_temp.sid('prod', 4), :'c1'::uuid, 'RAT-001', 'Raton inalambrico', null, 'storable', pg_temp.sid('cat', 2), :'ud'::uuid, 19.90, 9.50, '8400000000048'),
  (pg_temp.sid('prod', 5), :'c1'::uuid, 'PAP-A4', 'Papel A4 (caja 5 resmas)', null, 'storable', pg_temp.sid('cat', 3), :'ud'::uuid, 24.50, 15.00, null),
  (pg_temp.sid('prod', 6), :'c1'::uuid, 'SRV-INS', 'Servicio de instalacion (hora)', null, 'service', pg_temp.sid('cat', 4), :'hora'::uuid, 60.00, 0, null),
  (pg_temp.sid('prod', 7), :'c1'::uuid, 'TON-001', 'Toner negro', null, 'consumable', pg_temp.sid('cat', 3), :'ud'::uuid, 45.00, 30.00, null);

insert into product_taxes (company_id, product_id, tax_id, scope)
select :'c1'::uuid, pg_temp.sid('prod', n), :'t1'::uuid, 'sale' from generate_series(1, 7) n;
insert into product_taxes (company_id, product_id, tax_id, scope)
select :'c1'::uuid, pg_temp.sid('prod', n), :'t6'::uuid, 'purchase' from generate_series(1, 7) n where n <> 6;

-- -----------------------------------------------------------------------------
-- Maestros empresa 2 (minimo, para probar el aislamiento)
-- -----------------------------------------------------------------------------
insert into taxes (id, company_id, name, rate, scope) values
  (pg_temp.sid('tax', 101), :'c2'::uuid, 'IVA 21%', 21, 'sale');
insert into uom_categories (id, company_id, name) values (pg_temp.sid('uomcat', 101), :'c2'::uuid, 'Unidad');
insert into uoms (id, company_id, category_id, code, name, ratio, rounding, is_reference) values
  (pg_temp.sid('uom', 101), :'c2'::uuid, pg_temp.sid('uomcat', 101), 'UD', 'Unidad', 1, 1, true);
insert into warehouses (id, company_id, code, name) values (pg_temp.sid('wh', 3), :'c2'::uuid, 'PRIN', 'Almacen principal Norte');
insert into company_currencies (company_id, currency_code) values (:'c2'::uuid, 'EUR') on conflict do nothing;
-- mismo NIF que un tercero de la empresa 1: permitido, la unicidad es por empresa (R-13/R-14)
insert into partners (id, company_id, code, name, tax_id, is_customer) values
  (pg_temp.sid('partner', 101), :'c2'::uuid, 'C-00001', 'Oficinas Mediterraneo S.L.', 'B12345678', true),
  (pg_temp.sid('partner', 102), :'c2'::uuid, 'C-00002', 'Cliente Norte S.L.', 'B99999990', true);
insert into products (id, company_id, sku, name, type, uom_id, sale_price, standard_cost) values
  (pg_temp.sid('prod', 101), :'c2'::uuid, 'NRT-001', 'Producto demo Norte', 'storable', pg_temp.sid('uom', 101), 30.00, 10.00);

-- -----------------------------------------------------------------------------
-- INVENTARIO inicial: ajustes confirmados (2 almacenes) - empresa 1
-- Flujo igual al de la app: cabecera borrador -> lineas -> movimientos -> confirmar
-- -----------------------------------------------------------------------------
insert into inventory_adjustments (id, company_id, series_id, fiscal_year_id, number_seq, number, warehouse_id, adjustment_date, reason)
select pg_temp.sid('adj', 1), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, :'wh1'::uuid, date '2026-10-02', 'Carga de stock inicial'
  from pg_temp.nn(:'c1'::uuid, 'inventory_adjustment', date '2026-10-02') n;
insert into inventory_adjustment_lines (id, company_id, adjustment_id, line_no, product_id, quantity_delta, unit_cost) values
  (pg_temp.sid('adjl', 1), :'c1'::uuid, pg_temp.sid('adj', 1), 1, :'pr4'::uuid, 100, 9.50),
  (pg_temp.sid('adjl', 2), :'c1'::uuid, pg_temp.sid('adj', 1), 2, :'pr5'::uuid, 40, 15.00);
select fn_record_stock_move(:'c1'::uuid, :'pr4'::uuid, :'wh1'::uuid, 'adjustment_in', 100, 9.50, date '2026-10-02',
                            'inventory_adjustment', pg_temp.sid('adj', 1), pg_temp.sid('adjl', 1), :'u5'::uuid);
select fn_record_stock_move(:'c1'::uuid, :'pr5'::uuid, :'wh1'::uuid, 'adjustment_in', 40, 15.00, date '2026-10-02',
                            'inventory_adjustment', pg_temp.sid('adj', 1), pg_temp.sid('adjl', 2), :'u5'::uuid);
update inventory_adjustments set status = 'confirmed', confirmed_at = timestamptz '2026-10-02 10:00+02', confirmed_by = :'u2'::uuid
 where id = pg_temp.sid('adj', 1);

insert into inventory_adjustments (id, company_id, series_id, fiscal_year_id, number_seq, number, warehouse_id, adjustment_date, reason)
select pg_temp.sid('adj', 2), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, :'wh2'::uuid, date '2026-10-02', 'Stock inicial tienda'
  from pg_temp.nn(:'c1'::uuid, 'inventory_adjustment', date '2026-10-02') n;
insert into inventory_adjustment_lines (id, company_id, adjustment_id, line_no, product_id, quantity_delta, unit_cost) values
  (pg_temp.sid('adjl', 3), :'c1'::uuid, pg_temp.sid('adj', 2), 1, :'pr4'::uuid, 30, null),
  (pg_temp.sid('adjl', 4), :'c1'::uuid, pg_temp.sid('adj', 2), 2, :'pr3'::uuid, 10, null);
select fn_record_stock_move(:'c1'::uuid, :'pr4'::uuid, :'wh2'::uuid, 'adjustment_in', 30, null, date '2026-10-02',
                            'inventory_adjustment', pg_temp.sid('adj', 2), pg_temp.sid('adjl', 3), :'u5'::uuid);
select fn_record_stock_move(:'c1'::uuid, :'pr3'::uuid, :'wh2'::uuid, 'adjustment_in', 10, null, date '2026-10-02',
                            'inventory_adjustment', pg_temp.sid('adj', 2), pg_temp.sid('adjl', 4), :'u5'::uuid);
update inventory_adjustments set status = 'confirmed', confirmed_at = timestamptz '2026-10-02 10:30+02', confirmed_by = :'u2'::uuid
 where id = pg_temp.sid('adj', 2);

-- -----------------------------------------------------------------------------
-- COMPRAS: OC-1 (recepcion parcial), OC-2 (recibida), OC-3 (confirmada, pendiente)
-- -----------------------------------------------------------------------------
insert into purchase_orders (id, company_id, series_id, fiscal_year_id, number_seq, number, partner_id, order_date, warehouse_id,
                             expected_date, status, currency_code, prices_include_tax, payment_term_id, payment_method_id,
                             billing_address_id, amount_net, amount_tax, amount_total)
select pg_temp.sid('po', 1), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, :'p4'::uuid, date '2026-10-01', :'wh1'::uuid,
       date '2026-10-08', 'received_partial', 'EUR', false, :'pt2'::uuid, :'pm2'::uuid, pg_temp.sid('addr', 41),
       14950.00, 3139.50, 18089.50
  from pg_temp.nn(:'c1'::uuid, 'purchase_order', date '2026-10-01') n;
insert into purchase_order_lines (id, company_id, order_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net, qty_received, qty_invoiced) values
  (pg_temp.sid('pol', 1), :'c1'::uuid, pg_temp.sid('po', 1), 1, :'pr1'::uuid, 'Portatil 14 pulgadas', 20, :'ud'::uuid, 520.00, 10400.00, 12, 12),
  (pg_temp.sid('pol', 2), :'c1'::uuid, pg_temp.sid('po', 1), 2, :'pr2'::uuid, 'Monitor 24 pulgadas', 30, :'ud'::uuid, 105.00, 3150.00, 30, 30),
  (pg_temp.sid('pol', 3), :'c1'::uuid, pg_temp.sid('po', 1), 3, :'pr3'::uuid, 'Teclado mecanico', 50, :'ud'::uuid, 28.00, 1400.00, 50, 50);

insert into purchase_orders (id, company_id, series_id, fiscal_year_id, number_seq, number, partner_id, order_date, warehouse_id,
                             expected_date, status, currency_code, prices_include_tax, payment_term_id, payment_method_id,
                             billing_address_id, amount_net, amount_tax, amount_total)
select pg_temp.sid('po', 2), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, :'p4'::uuid, date '2026-10-15', :'wh1'::uuid,
       date '2026-10-22', 'received', 'EUR', false, :'pt2'::uuid, :'pm2'::uuid, pg_temp.sid('addr', 41),
       5350.00, 1123.50, 6473.50
  from pg_temp.nn(:'c1'::uuid, 'purchase_order', date '2026-10-15') n;
insert into purchase_order_lines (id, company_id, order_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net, qty_received) values
  (pg_temp.sid('pol', 4), :'c1'::uuid, pg_temp.sid('po', 2), 1, :'pr1'::uuid, 'Portatil 14 pulgadas', 10, :'ud'::uuid, 535.00, 5350.00, 10);

insert into purchase_orders (id, company_id, series_id, fiscal_year_id, number_seq, number, partner_id, order_date, warehouse_id,
                             expected_date, status, currency_code, prices_include_tax, payment_term_id, payment_method_id,
                             billing_address_id, amount_net, amount_tax, amount_total)
select pg_temp.sid('po', 3), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, :'p5'::uuid, date '2026-12-01', :'wh1'::uuid,
       date '2026-12-15', 'confirmed', 'EUR', false, :'pt3'::uuid, :'pm2'::uuid, pg_temp.sid('addr', 51),
       1500.00, 315.00, 1815.00
  from pg_temp.nn(:'c1'::uuid, 'purchase_order', date '2026-12-01') n;
insert into purchase_order_lines (id, company_id, order_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net) values
  (pg_temp.sid('pol', 5), :'c1'::uuid, pg_temp.sid('po', 3), 1, :'pr5'::uuid, 'Papel A4 (caja 5 resmas)', 100, :'ud'::uuid, 15.00, 1500.00);

insert into purchase_order_line_taxes (company_id, line_id, tax_id, tax_name, tax_rate)
select l.company_id, l.id, :'t6'::uuid, 'IVA soportado 21%', 21 from purchase_order_lines l where l.company_id = :'c1'::uuid;

-- Recepcion 1 (2026-10-08): borrador -> lineas -> movimientos -> validada
insert into purchase_receipts (id, company_id, series_id, fiscal_year_id, number_seq, number, order_id, partner_id, warehouse_id,
                               receipt_date, supplier_delivery_note)
select pg_temp.sid('rec', 1), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, pg_temp.sid('po', 1), :'p4'::uuid, :'wh1'::uuid,
       date '2026-10-08', 'ALB-DT-7781'
  from pg_temp.nn(:'c1'::uuid, 'purchase_receipt', date '2026-10-08') n;
insert into purchase_receipt_lines (id, company_id, receipt_id, line_no, order_line_id, product_id, uom_id, quantity, quantity_base, unit_cost) values
  (pg_temp.sid('recl', 1), :'c1'::uuid, pg_temp.sid('rec', 1), 1, pg_temp.sid('pol', 1), :'pr1'::uuid, :'ud'::uuid, 12, 12, 520.00),
  (pg_temp.sid('recl', 2), :'c1'::uuid, pg_temp.sid('rec', 1), 2, pg_temp.sid('pol', 2), :'pr2'::uuid, :'ud'::uuid, 30, 30, 105.00),
  (pg_temp.sid('recl', 3), :'c1'::uuid, pg_temp.sid('rec', 1), 3, pg_temp.sid('pol', 3), :'pr3'::uuid, :'ud'::uuid, 50, 50, 28.00);
select fn_record_stock_move(:'c1'::uuid, :'pr1'::uuid, :'wh1'::uuid, 'purchase_in', 12, 520.00, date '2026-10-08',
                            'purchase_receipt', pg_temp.sid('rec', 1), pg_temp.sid('recl', 1), :'u5'::uuid);
select fn_record_stock_move(:'c1'::uuid, :'pr2'::uuid, :'wh1'::uuid, 'purchase_in', 30, 105.00, date '2026-10-08',
                            'purchase_receipt', pg_temp.sid('rec', 1), pg_temp.sid('recl', 2), :'u5'::uuid);
select fn_record_stock_move(:'c1'::uuid, :'pr3'::uuid, :'wh1'::uuid, 'purchase_in', 50, 28.00, date '2026-10-08',
                            'purchase_receipt', pg_temp.sid('rec', 1), pg_temp.sid('recl', 3), :'u5'::uuid);
update purchase_receipts set status = 'validated', validated_at = timestamptz '2026-10-08 11:00+02', validated_by = :'u5'::uuid
 where id = pg_temp.sid('rec', 1);

-- Entrega 1 de ventas se registra mas abajo (2026-10-15) para respetar el orden cronologico del coste medio.
-- Pedido de venta, reserva y albaran:
insert into sales_quotes (id, company_id, series_id, fiscal_year_id, number_seq, number, partner_id, quote_date, valid_until, status,
                          currency_code, prices_include_tax, payment_term_id, payment_method_id, billing_address_id, delivery_address_id,
                          salesperson_id, amount_net, amount_tax, amount_total)
select pg_temp.sid('quote', 1), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, :'p1'::uuid, date '2026-10-12', date '2026-11-12', 'accepted',
       'EUR', false, :'pt2'::uuid, :'pm2'::uuid, pg_temp.sid('addr', 11), pg_temp.sid('addr', 12), :'u3'::uuid, 4780.00, 1003.80, 5783.80
  from pg_temp.nn(:'c1'::uuid, 'sales_quote', date '2026-10-12') n;
insert into sales_quote_lines (id, company_id, quote_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net) values
  (pg_temp.sid('ql', 1), :'c1'::uuid, pg_temp.sid('quote', 1), 1, :'pr1'::uuid, 'Portatil 14 pulgadas', 5, :'ud'::uuid, 749.00, 3745.00),
  (pg_temp.sid('ql', 2), :'c1'::uuid, pg_temp.sid('quote', 1), 2, :'pr2'::uuid, 'Monitor 24 pulgadas', 5, :'ud'::uuid, 159.00, 795.00),
  (pg_temp.sid('ql', 3), :'c1'::uuid, pg_temp.sid('quote', 1), 3, :'pr6'::uuid, 'Servicio de instalacion (hora)', 4, :'hora'::uuid, 60.00, 240.00);

insert into sales_quotes (id, company_id, series_id, fiscal_year_id, number_seq, number, partner_id, quote_date, valid_until, status,
                          currency_code, prices_include_tax, payment_term_id, payment_method_id, billing_address_id,
                          salesperson_id, amount_net, amount_tax, amount_total)
select pg_temp.sid('quote', 2), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, :'p2'::uuid, date '2026-12-05', date '2027-01-04', 'draft',
       'EUR', false, :'pt2'::uuid, :'pm2'::uuid, pg_temp.sid('addr', 21), :'u3'::uuid, 499.00, 104.79, 603.79
  from pg_temp.nn(:'c1'::uuid, 'sales_quote', date '2026-12-05') n;
insert into sales_quote_lines (id, company_id, quote_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net) values
  (pg_temp.sid('ql', 4), :'c1'::uuid, pg_temp.sid('quote', 2), 1, :'pr3'::uuid, 'Teclado mecanico', 10, :'ud'::uuid, 49.90, 499.00);
insert into sales_quote_line_taxes (company_id, line_id, tax_id, tax_name, tax_rate)
select l.company_id, l.id, :'t1'::uuid, 'IVA 21%', 21 from sales_quote_lines l where l.company_id = :'c1'::uuid;

insert into sales_orders (id, company_id, series_id, fiscal_year_id, number_seq, number, partner_id, order_date, quote_id, warehouse_id,
                          promised_date, status, delivery_status, invoice_status, currency_code, prices_include_tax, payment_term_id,
                          payment_method_id, billing_address_id, delivery_address_id, salesperson_id, amount_net, amount_tax, amount_total)
select pg_temp.sid('order', 1), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, :'p1'::uuid, date '2026-10-13', pg_temp.sid('quote', 1), :'wh1'::uuid,
       date '2026-10-20', 'confirmed', 'partial', 'partial', 'EUR', false, :'pt2'::uuid, :'pm2'::uuid,
       pg_temp.sid('addr', 11), pg_temp.sid('addr', 12), :'u3'::uuid, 4780.00, 1003.80, 5783.80
  from pg_temp.nn(:'c1'::uuid, 'sales_order', date '2026-10-13') n;
insert into sales_order_lines (id, company_id, order_id, quote_line_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net, qty_delivered, qty_invoiced) values
  (pg_temp.sid('ol', 1), :'c1'::uuid, pg_temp.sid('order', 1), pg_temp.sid('ql', 1), 1, :'pr1'::uuid, 'Portatil 14 pulgadas', 5, :'ud'::uuid, 749.00, 3745.00, 5, 5),
  (pg_temp.sid('ol', 2), :'c1'::uuid, pg_temp.sid('order', 1), pg_temp.sid('ql', 2), 2, :'pr2'::uuid, 'Monitor 24 pulgadas', 5, :'ud'::uuid, 159.00, 795.00, 3, 3),
  (pg_temp.sid('ol', 3), :'c1'::uuid, pg_temp.sid('order', 1), pg_temp.sid('ql', 3), 3, :'pr6'::uuid, 'Servicio de instalacion (hora)', 4, :'hora'::uuid, 60.00, 240.00, 4, 4);
insert into sales_order_line_taxes (company_id, line_id, tax_id, tax_name, tax_rate)
select l.company_id, l.id, :'t1'::uuid, 'IVA 21%', 21 from sales_order_lines l where l.company_id = :'c1'::uuid;

-- Reservas: la de portatiles ya consumida por el albaran; quedan 2 monitores reservados
insert into stock_reservations (id, company_id, order_line_id, product_id, warehouse_id, quantity, status) values
  (pg_temp.sid('res', 1), :'c1'::uuid, pg_temp.sid('ol', 1), :'pr1'::uuid, :'wh1'::uuid, 0, 'consumed'),
  (pg_temp.sid('res', 2), :'c1'::uuid, pg_temp.sid('ol', 2), :'pr2'::uuid, :'wh1'::uuid, 2, 'active');
update stock_levels set qty_reserved = 2
 where company_id = :'c1'::uuid and product_id = :'pr2'::uuid and warehouse_id = :'wh1'::uuid;

-- Albaran 1 (2026-10-15): 5 portatiles y 3 monitores
insert into sales_deliveries (id, company_id, series_id, fiscal_year_id, number_seq, number, order_id, partner_id, warehouse_id,
                              delivery_date, delivery_address_id)
select pg_temp.sid('del', 1), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, pg_temp.sid('order', 1), :'p1'::uuid, :'wh1'::uuid,
       date '2026-10-15', pg_temp.sid('addr', 12)
  from pg_temp.nn(:'c1'::uuid, 'sales_delivery', date '2026-10-15') n;
insert into sales_delivery_lines (id, company_id, delivery_id, line_no, order_line_id, product_id, uom_id, quantity, quantity_base) values
  (pg_temp.sid('dl', 1), :'c1'::uuid, pg_temp.sid('del', 1), 1, pg_temp.sid('ol', 1), :'pr1'::uuid, :'ud'::uuid, 5, 5),
  (pg_temp.sid('dl', 2), :'c1'::uuid, pg_temp.sid('del', 1), 2, pg_temp.sid('ol', 2), :'pr2'::uuid, :'ud'::uuid, 3, 3);
select fn_record_stock_move(:'c1'::uuid, :'pr1'::uuid, :'wh1'::uuid, 'sale_out', 5, null, date '2026-10-15',
                            'sales_delivery', pg_temp.sid('del', 1), pg_temp.sid('dl', 1), :'u5'::uuid);
select fn_record_stock_move(:'c1'::uuid, :'pr2'::uuid, :'wh1'::uuid, 'sale_out', 3, null, date '2026-10-15',
                            'sales_delivery', pg_temp.sid('del', 1), pg_temp.sid('dl', 2), :'u5'::uuid);
update sales_deliveries set status = 'validated', validated_at = timestamptz '2026-10-15 16:00+02', validated_by = :'u5'::uuid
 where id = pg_temp.sid('del', 1);

-- Recepcion 2 (2026-10-22): segundo lote de portatiles a otro precio -> recalcula el coste medio
insert into purchase_receipts (id, company_id, series_id, fiscal_year_id, number_seq, number, order_id, partner_id, warehouse_id,
                               receipt_date, supplier_delivery_note)
select pg_temp.sid('rec', 2), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, pg_temp.sid('po', 2), :'p4'::uuid, :'wh1'::uuid,
       date '2026-10-22', 'ALB-DT-7902'
  from pg_temp.nn(:'c1'::uuid, 'purchase_receipt', date '2026-10-22') n;
insert into purchase_receipt_lines (id, company_id, receipt_id, line_no, order_line_id, product_id, uom_id, quantity, quantity_base, unit_cost) values
  (pg_temp.sid('recl', 4), :'c1'::uuid, pg_temp.sid('rec', 2), 1, pg_temp.sid('pol', 4), :'pr1'::uuid, :'ud'::uuid, 10, 10, 535.00);
select fn_record_stock_move(:'c1'::uuid, :'pr1'::uuid, :'wh1'::uuid, 'purchase_in', 10, 535.00, date '2026-10-22',
                            'purchase_receipt', pg_temp.sid('rec', 2), pg_temp.sid('recl', 4), :'u5'::uuid);
update purchase_receipts set status = 'validated', validated_at = timestamptz '2026-10-22 12:00+02', validated_by = :'u5'::uuid
 where id = pg_temp.sid('rec', 2);

-- Ajuste negativo (2026-11-20): rotura de 2 teclados en el almacen central
insert into inventory_adjustments (id, company_id, series_id, fiscal_year_id, number_seq, number, warehouse_id, adjustment_date, reason)
select pg_temp.sid('adj', 3), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, :'wh1'::uuid, date '2026-11-20', 'Rotura en almacen'
  from pg_temp.nn(:'c1'::uuid, 'inventory_adjustment', date '2026-11-20') n;
insert into inventory_adjustment_lines (id, company_id, adjustment_id, line_no, product_id, quantity_delta) values
  (pg_temp.sid('adjl', 5), :'c1'::uuid, pg_temp.sid('adj', 3), 1, :'pr3'::uuid, -2);
select fn_record_stock_move(:'c1'::uuid, :'pr3'::uuid, :'wh1'::uuid, 'adjustment_out', 2, null, date '2026-11-20',
                            'inventory_adjustment', pg_temp.sid('adj', 3), pg_temp.sid('adjl', 5), :'u5'::uuid);
update inventory_adjustments set status = 'confirmed', confirmed_at = timestamptz '2026-11-20 09:00+01', confirmed_by = :'u2'::uuid
 where id = pg_temp.sid('adj', 3);

-- -----------------------------------------------------------------------------
-- FACTURA DE PROVEEDOR FP-1 (numero del proveedor DT-2026-0457) y pago parcial
-- Flujo: borrador con lineas/impuestos/vencimientos -> confirmar (queda inmutable)
-- -----------------------------------------------------------------------------
insert into supplier_invoices (id, company_id, series_id, fiscal_year_id, number_seq, number, supplier_invoice_number, partner_id,
                               invoice_date, due_date, currency_code, prices_include_tax, payment_term_id, payment_method_id,
                               billing_address_id, amount_net, amount_tax, amount_total)
select pg_temp.sid('si', 1), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, 'DT-2026-0457', :'p4'::uuid,
       date '2026-10-10', date '2026-11-09', 'EUR', false, :'pt2'::uuid, :'pm2'::uuid, pg_temp.sid('addr', 41),
       10790.00, 2265.90, 13055.90
  from pg_temp.nn(:'c1'::uuid, 'supplier_invoice', date '2026-10-10') n;
insert into supplier_invoice_lines (id, company_id, invoice_id, order_line_id, receipt_line_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net) values
  (pg_temp.sid('sil', 1), :'c1'::uuid, pg_temp.sid('si', 1), pg_temp.sid('pol', 1), pg_temp.sid('recl', 1), 1, :'pr1'::uuid, 'Portatil 14 pulgadas', 12, :'ud'::uuid, 520.00, 6240.00),
  (pg_temp.sid('sil', 2), :'c1'::uuid, pg_temp.sid('si', 1), pg_temp.sid('pol', 2), pg_temp.sid('recl', 2), 2, :'pr2'::uuid, 'Monitor 24 pulgadas', 30, :'ud'::uuid, 105.00, 3150.00),
  (pg_temp.sid('sil', 3), :'c1'::uuid, pg_temp.sid('si', 1), pg_temp.sid('pol', 3), pg_temp.sid('recl', 3), 3, :'pr3'::uuid, 'Teclado mecanico', 50, :'ud'::uuid, 28.00, 1400.00);
insert into supplier_invoice_line_taxes (company_id, invoice_id, line_id, tax_id, tax_name, tax_rate)
select l.company_id, l.invoice_id, l.id, :'t6'::uuid, 'IVA soportado 21%', 21
  from supplier_invoice_lines l where l.invoice_id = pg_temp.sid('si', 1);
insert into supplier_invoice_taxes (company_id, invoice_id, tax_id, tax_name, tax_rate, base_amount, tax_amount) values
  (:'c1'::uuid, pg_temp.sid('si', 1), :'t6'::uuid, 'IVA soportado 21%', 21, 10790.00, 2265.90);
insert into supplier_invoice_installments (company_id, invoice_id, seq, due_date, amount, amount_residual) values
  (:'c1'::uuid, pg_temp.sid('si', 1), 1, date '2026-11-09', 13055.90, 13055.90);
update supplier_invoices
   set status = 'confirmed', partner_snapshot = pg_temp.snap(partner_id), confirmed_at = timestamptz '2026-10-10 12:00+02',
       confirmed_by = :'u4'::uuid, amount_residual = amount_total
 where id = pg_temp.sid('si', 1);

-- Pago PG-1 (2026-11-12): 8.000,00 EUR a cuenta de FP-1
insert into payments (id, company_id, series_id, fiscal_year_id, number_seq, number, direction, partner_id, payment_date, amount,
                      currency_code, payment_method_id, reference)
select pg_temp.sid('pay', 1), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, 'outbound', :'p4'::uuid, date '2026-11-12', 8000.00,
       'EUR', :'pm2'::uuid, 'TRF 2026-11-12 DT-0457'
  from pg_temp.nn(:'c1'::uuid, 'payment_out', date '2026-11-12') n;
insert into payment_allocations (company_id, payment_id, direction, partner_id, supplier_invoice_id, amount) values
  (:'c1'::uuid, pg_temp.sid('pay', 1), 'outbound', :'p4'::uuid, pg_temp.sid('si', 1), 8000.00);
update supplier_invoice_installments set amount_residual = 5055.90 where invoice_id = pg_temp.sid('si', 1) and seq = 1;
update supplier_invoices set amount_residual = 5055.90, payment_status = 'partial' where id = pg_temp.sid('si', 1);

-- -----------------------------------------------------------------------------
-- FACTURAS DE VENTA: FV-1 (desde pedido/albaran), FV-2 (directa, servicio),
-- FV-3 (precios con IVA incluido, contado), FR-1 (rectificativa parcial de FV-2), borrador
-- -----------------------------------------------------------------------------
-- FV-1
insert into sales_invoices (id, company_id, invoice_type, partner_id, invoice_date, due_date, currency_code, prices_include_tax,
                            payment_term_id, payment_method_id, billing_address_id, delivery_address_id, salesperson_id,
                            amount_net, amount_tax, amount_total)
values (pg_temp.sid('inv', 1), :'c1'::uuid, 'invoice', :'p1'::uuid, date '2026-10-16', date '2026-11-15', 'EUR', false,
        :'pt2'::uuid, :'pm2'::uuid, pg_temp.sid('addr', 11), pg_temp.sid('addr', 12), :'u3'::uuid, 4462.00, 937.02, 5399.02);
insert into sales_invoice_lines (id, company_id, invoice_id, order_line_id, delivery_line_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net) values
  (pg_temp.sid('il', 1), :'c1'::uuid, pg_temp.sid('inv', 1), pg_temp.sid('ol', 1), pg_temp.sid('dl', 1), 1, :'pr1'::uuid, 'Portatil 14 pulgadas', 5, :'ud'::uuid, 749.00, 3745.00),
  (pg_temp.sid('il', 2), :'c1'::uuid, pg_temp.sid('inv', 1), pg_temp.sid('ol', 2), pg_temp.sid('dl', 2), 2, :'pr2'::uuid, 'Monitor 24 pulgadas', 3, :'ud'::uuid, 159.00, 477.00),
  (pg_temp.sid('il', 3), :'c1'::uuid, pg_temp.sid('inv', 1), pg_temp.sid('ol', 3), null, 3, :'pr6'::uuid, 'Servicio de instalacion (hora)', 4, :'hora'::uuid, 60.00, 240.00);
insert into sales_invoice_line_taxes (company_id, invoice_id, line_id, tax_id, tax_name, tax_rate)
select l.company_id, l.invoice_id, l.id, :'t1'::uuid, 'IVA 21%', 21 from sales_invoice_lines l where l.invoice_id = pg_temp.sid('inv', 1);
insert into sales_invoice_taxes (company_id, invoice_id, tax_id, tax_name, tax_rate, base_amount, tax_amount) values
  (:'c1'::uuid, pg_temp.sid('inv', 1), :'t1'::uuid, 'IVA 21%', 21, 4462.00, 937.02);
insert into sales_invoice_installments (company_id, invoice_id, seq, due_date, amount, amount_residual) values
  (:'c1'::uuid, pg_temp.sid('inv', 1), 1, date '2026-11-15', 5399.02, 5399.02);
update sales_invoices s
   set series_id = n.o_series, fiscal_year_id = n.o_fy, number_seq = n.o_seq, number = n.o_number, status = 'confirmed',
       partner_snapshot = pg_temp.snap(s.partner_id), confirmed_at = timestamptz '2026-10-16 09:30+02', confirmed_by = :'u3'::uuid,
       amount_residual = s.amount_total
  from pg_temp.nn(:'c1'::uuid, 'sales_invoice', date '2026-10-16', true) n
 where s.id = pg_temp.sid('inv', 1);

-- FV-2 (directa, servicio)
insert into sales_invoices (id, company_id, invoice_type, partner_id, invoice_date, due_date, currency_code, prices_include_tax,
                            payment_term_id, payment_method_id, billing_address_id, salesperson_id, amount_net, amount_tax, amount_total)
values (pg_temp.sid('inv', 2), :'c1'::uuid, 'invoice', :'p2'::uuid, date '2026-11-03', date '2026-12-03', 'EUR', false,
        :'pt2'::uuid, :'pm2'::uuid, pg_temp.sid('addr', 21), :'u3'::uuid, 600.00, 126.00, 726.00);
insert into sales_invoice_lines (id, company_id, invoice_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net) values
  (pg_temp.sid('il', 4), :'c1'::uuid, pg_temp.sid('inv', 2), 1, :'pr6'::uuid, 'Servicio de instalacion (hora)', 10, :'hora'::uuid, 60.00, 600.00);
insert into sales_invoice_line_taxes (company_id, invoice_id, line_id, tax_id, tax_name, tax_rate)
select l.company_id, l.invoice_id, l.id, :'t1'::uuid, 'IVA 21%', 21 from sales_invoice_lines l where l.invoice_id = pg_temp.sid('inv', 2);
insert into sales_invoice_taxes (company_id, invoice_id, tax_id, tax_name, tax_rate, base_amount, tax_amount) values
  (:'c1'::uuid, pg_temp.sid('inv', 2), :'t1'::uuid, 'IVA 21%', 21, 600.00, 126.00);
insert into sales_invoice_installments (company_id, invoice_id, seq, due_date, amount, amount_residual) values
  (:'c1'::uuid, pg_temp.sid('inv', 2), 1, date '2026-12-03', 726.00, 726.00);
update sales_invoices s
   set series_id = n.o_series, fiscal_year_id = n.o_fy, number_seq = n.o_seq, number = n.o_number, status = 'confirmed',
       partner_snapshot = pg_temp.snap(s.partner_id), confirmed_at = timestamptz '2026-11-03 10:00+01', confirmed_by = :'u3'::uuid,
       amount_residual = s.amount_total
  from pg_temp.nn(:'c1'::uuid, 'sales_invoice', date '2026-11-03', true) n
 where s.id = pg_temp.sid('inv', 2);

-- FR-1: rectificativa parcial de FV-2 (2 horas facturadas de mas); reduce el pendiente del original
insert into sales_invoices (id, company_id, invoice_type, partner_id, invoice_date, due_date, rectified_invoice_id, rectification_reason,
                            currency_code, prices_include_tax, payment_term_id, payment_method_id, billing_address_id, salesperson_id,
                            amount_net, amount_tax, amount_total)
values (pg_temp.sid('inv', 4), :'c1'::uuid, 'credit_note', :'p2'::uuid, date '2026-11-10', date '2026-11-10', pg_temp.sid('inv', 2),
        'Dos horas de servicio facturadas de mas', 'EUR', false, :'pt2'::uuid, :'pm2'::uuid, pg_temp.sid('addr', 21), :'u3'::uuid,
        120.00, 25.20, 145.20);
insert into sales_invoice_lines (id, company_id, invoice_id, rectified_line_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net) values
  (pg_temp.sid('il', 5), :'c1'::uuid, pg_temp.sid('inv', 4), pg_temp.sid('il', 4), 1, :'pr6'::uuid, 'Servicio de instalacion (hora)', 2, :'hora'::uuid, 60.00, 120.00);
insert into sales_invoice_line_taxes (company_id, invoice_id, line_id, tax_id, tax_name, tax_rate)
select l.company_id, l.invoice_id, l.id, :'t1'::uuid, 'IVA 21%', 21 from sales_invoice_lines l where l.invoice_id = pg_temp.sid('inv', 4);
insert into sales_invoice_taxes (company_id, invoice_id, tax_id, tax_name, tax_rate, base_amount, tax_amount) values
  (:'c1'::uuid, pg_temp.sid('inv', 4), :'t1'::uuid, 'IVA 21%', 21, 120.00, 25.20);
update sales_invoices s
   set series_id = n.o_series, fiscal_year_id = n.o_fy, number_seq = n.o_seq, number = n.o_number, status = 'confirmed',
       partner_snapshot = pg_temp.snap(s.partner_id), confirmed_at = timestamptz '2026-11-10 10:00+01', confirmed_by = :'u3'::uuid,
       amount_residual = 0, payment_status = 'paid'
  from pg_temp.nn(:'c1'::uuid, 'sales_credit_note', date '2026-11-10', true) n
 where s.id = pg_temp.sid('inv', 4);
update sales_invoice_installments set amount_residual = 580.80 where invoice_id = pg_temp.sid('inv', 2) and seq = 1;
update sales_invoices set amount_residual = 580.80, payment_status = 'partial' where id = pg_temp.sid('inv', 2);

-- FV-3 (precios con IVA incluido, 72,60 = 60,00 + 12,60; contado)
insert into sales_invoices (id, company_id, invoice_type, partner_id, invoice_date, due_date, currency_code, prices_include_tax,
                            payment_term_id, payment_method_id, billing_address_id, salesperson_id, amount_net, amount_tax, amount_total)
values (pg_temp.sid('inv', 3), :'c1'::uuid, 'invoice', :'p3'::uuid, date '2026-11-25', date '2026-11-25', 'EUR', true,
        :'pt1'::uuid, :'pm1'::uuid, pg_temp.sid('addr', 31), :'u3'::uuid, 60.00, 12.60, 72.60);
insert into sales_invoice_lines (id, company_id, invoice_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net) values
  (pg_temp.sid('il', 6), :'c1'::uuid, pg_temp.sid('inv', 3), 1, :'pr6'::uuid, 'Servicio de instalacion (hora)', 1, :'hora'::uuid, 72.60, 72.60);
insert into sales_invoice_line_taxes (company_id, invoice_id, line_id, tax_id, tax_name, tax_rate)
select l.company_id, l.invoice_id, l.id, :'t1'::uuid, 'IVA 21%', 21 from sales_invoice_lines l where l.invoice_id = pg_temp.sid('inv', 3);
insert into sales_invoice_taxes (company_id, invoice_id, tax_id, tax_name, tax_rate, base_amount, tax_amount) values
  (:'c1'::uuid, pg_temp.sid('inv', 3), :'t1'::uuid, 'IVA 21%', 21, 60.00, 12.60);
insert into sales_invoice_installments (company_id, invoice_id, seq, due_date, amount, amount_residual) values
  (:'c1'::uuid, pg_temp.sid('inv', 3), 1, date '2026-11-25', 72.60, 72.60);
update sales_invoices s
   set series_id = n.o_series, fiscal_year_id = n.o_fy, number_seq = n.o_seq, number = n.o_number, status = 'confirmed',
       partner_snapshot = pg_temp.snap(s.partner_id), confirmed_at = timestamptz '2026-11-25 12:00+01', confirmed_by = :'u3'::uuid,
       amount_residual = s.amount_total
  from pg_temp.nn(:'c1'::uuid, 'sales_invoice', date '2026-11-25', true) n
 where s.id = pg_temp.sid('inv', 3);

-- Borrador (sin numero)
insert into sales_invoices (id, company_id, invoice_type, partner_id, invoice_date, due_date, currency_code, prices_include_tax,
                            payment_term_id, payment_method_id, billing_address_id, salesperson_id, amount_net, amount_tax, amount_total)
values (pg_temp.sid('inv', 5), :'c1'::uuid, 'invoice', :'p1'::uuid, date '2026-12-07', date '2027-01-06', 'EUR', false,
        :'pt2'::uuid, :'pm2'::uuid, pg_temp.sid('addr', 11), :'u3'::uuid, 120.00, 25.20, 145.20);
insert into sales_invoice_lines (id, company_id, invoice_id, line_no, product_id, description, quantity, uom_id, unit_price, line_net) values
  (pg_temp.sid('il', 7), :'c1'::uuid, pg_temp.sid('inv', 5), 1, :'pr6'::uuid, 'Servicio de instalacion (hora)', 2, :'hora'::uuid, 60.00, 120.00);
insert into sales_invoice_line_taxes (company_id, invoice_id, line_id, tax_id, tax_name, tax_rate)
select l.company_id, l.invoice_id, l.id, :'t1'::uuid, 'IVA 21%', 21 from sales_invoice_lines l where l.invoice_id = pg_temp.sid('inv', 5);

-- Cobros: CO-1 3.000,00 sobre FV-1 (parcial); CO-2 72,60 en efectivo sobre FV-3 (total)
insert into payments (id, company_id, series_id, fiscal_year_id, number_seq, number, direction, partner_id, payment_date, amount,
                      currency_code, payment_method_id, reference)
select pg_temp.sid('pay', 2), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, 'inbound', :'p1'::uuid, date '2026-11-20', 3000.00,
       'EUR', :'pm2'::uuid, 'Ingreso parcial FV-2026-0001'
  from pg_temp.nn(:'c1'::uuid, 'payment_in', date '2026-11-20') n;
insert into payment_allocations (company_id, payment_id, direction, partner_id, sales_invoice_id, amount) values
  (:'c1'::uuid, pg_temp.sid('pay', 2), 'inbound', :'p1'::uuid, pg_temp.sid('inv', 1), 3000.00);
update sales_invoice_installments set amount_residual = 2399.02 where invoice_id = pg_temp.sid('inv', 1) and seq = 1;
update sales_invoices set amount_residual = 2399.02, payment_status = 'partial' where id = pg_temp.sid('inv', 1);

insert into payments (id, company_id, series_id, fiscal_year_id, number_seq, number, direction, partner_id, payment_date, amount,
                      currency_code, payment_method_id, reference)
select pg_temp.sid('pay', 3), :'c1'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, 'inbound', :'p3'::uuid, date '2026-11-25', 72.60,
       'EUR', :'pm1'::uuid, 'Efectivo en mostrador'
  from pg_temp.nn(:'c1'::uuid, 'payment_in', date '2026-11-25') n;
insert into payment_allocations (company_id, payment_id, direction, partner_id, sales_invoice_id, amount) values
  (:'c1'::uuid, pg_temp.sid('pay', 3), 'inbound', :'p3'::uuid, pg_temp.sid('inv', 3), 72.60);
update sales_invoice_installments set amount_residual = 0 where invoice_id = pg_temp.sid('inv', 3) and seq = 1;
update sales_invoices set amount_residual = 0, payment_status = 'paid' where id = pg_temp.sid('inv', 3);

-- -----------------------------------------------------------------------------
-- Empresa 2: un ajuste con su movimiento (prueba de aislamiento)
-- -----------------------------------------------------------------------------
insert into inventory_adjustments (id, company_id, series_id, fiscal_year_id, number_seq, number, warehouse_id, adjustment_date, reason)
select pg_temp.sid('adj', 101), :'c2'::uuid, n.o_series, n.o_fy, n.o_seq, n.o_number, :'wh3'::uuid, date '2026-11-02', 'Stock inicial'
  from pg_temp.nn(:'c2'::uuid, 'inventory_adjustment', date '2026-11-02') n;
insert into inventory_adjustment_lines (id, company_id, adjustment_id, line_no, product_id, quantity_delta, unit_cost) values
  (pg_temp.sid('adjl', 101), :'c2'::uuid, pg_temp.sid('adj', 101), 1, pg_temp.sid('prod', 101), 25, 10.00);
select fn_record_stock_move(:'c2'::uuid, pg_temp.sid('prod', 101), :'wh3'::uuid, 'adjustment_in', 25, 10.00, date '2026-11-02',
                            'inventory_adjustment', pg_temp.sid('adj', 101), pg_temp.sid('adjl', 101), :'u2'::uuid);
update inventory_adjustments set status = 'confirmed', confirmed_at = timestamptz '2026-11-02 10:00+01', confirmed_by = :'u2'::uuid
 where id = pg_temp.sid('adj', 101);

-- -----------------------------------------------------------------------------
-- Eventos de dominio (ADR-013) generados a partir de lo confirmado
-- -----------------------------------------------------------------------------
insert into domain_events (company_id, event_type, aggregate_type, aggregate_id, occurred_at, payload)
select i.company_id,
       case i.invoice_type when 'invoice' then 'SalesInvoiceConfirmed' else 'SalesCreditNoteConfirmed' end,
       'sales_invoice', i.id, i.confirmed_at,
       jsonb_build_object('number', i.number, 'date', i.invoice_date, 'partner_id', i.partner_id,
         'currency_code', i.currency_code, 'exchange_rate', i.exchange_rate::text,
         'amount_net', i.amount_net::text, 'amount_tax', i.amount_tax::text, 'amount_total', i.amount_total::text,
         'amount_net_base', (i.amount_net * i.exchange_rate)::text, 'amount_total_base', (i.amount_total * i.exchange_rate)::text,
         'taxes', (select jsonb_agg(jsonb_build_object('tax_id', t.tax_id, 'tax_name', t.tax_name, 'tax_rate', t.tax_rate::text,
                                                         'base', t.base_amount::text, 'amount', t.tax_amount::text))
                     from sales_invoice_taxes t where t.invoice_id = i.id),
         'rectified_invoice_id', i.rectified_invoice_id)
  from sales_invoices i where i.status = 'confirmed';

insert into domain_events (company_id, event_type, aggregate_type, aggregate_id, occurred_at, payload)
select i.company_id, 'SupplierInvoiceConfirmed', 'supplier_invoice', i.id, i.confirmed_at,
       jsonb_build_object('number', i.number, 'supplier_invoice_number', i.supplier_invoice_number, 'date', i.invoice_date,
         'partner_id', i.partner_id, 'currency_code', i.currency_code, 'exchange_rate', i.exchange_rate::text,
         'amount_net', i.amount_net::text, 'amount_tax', i.amount_tax::text, 'amount_total', i.amount_total::text,
         'taxes', (select jsonb_agg(jsonb_build_object('tax_id', t.tax_id, 'tax_name', t.tax_name, 'tax_rate', t.tax_rate::text,
                                                         'base', t.base_amount::text, 'amount', t.tax_amount::text))
                     from supplier_invoice_taxes t where t.invoice_id = i.id))
  from supplier_invoices i where i.status = 'confirmed';

insert into domain_events (company_id, event_type, aggregate_type, aggregate_id, occurred_at, payload)
select p.company_id, 'PaymentPosted', 'payment', p.id, p.created_at,
       jsonb_build_object('number', p.number, 'direction', p.direction, 'partner_id', p.partner_id, 'date', p.payment_date,
         'amount', p.amount::text, 'currency_code', p.currency_code, 'payment_method_id', p.payment_method_id,
         'allocations', (select jsonb_agg(jsonb_build_object('sales_invoice_id', a.sales_invoice_id,
                                                              'supplier_invoice_id', a.supplier_invoice_id, 'amount', a.amount::text))
                           from payment_allocations a where a.payment_id = p.id))
  from payments p where p.status = 'posted';

insert into domain_events (company_id, event_type, aggregate_type, aggregate_id, occurred_at, payload)
select a.company_id, 'InventoryAdjustmentConfirmed', 'inventory_adjustment', a.id, a.confirmed_at,
       jsonb_build_object('number', a.number, 'reason', a.reason, 'warehouse_id', a.warehouse_id, 'date', a.adjustment_date)
  from inventory_adjustments a where a.status = 'confirmed';

-- La contabilidad de existencias es F3: estos eventos se marcan como omitidos
insert into domain_events (company_id, event_type, aggregate_type, aggregate_id, occurred_at, payload, accounting_status, processed_at)
select m.company_id, 'StockMoveRecorded', 'stock_move', m.id, m.created_at,
       jsonb_build_object('product_id', m.product_id, 'warehouse_id', m.warehouse_id, 'move_type', m.move_type,
         'quantity', m.quantity::text, 'unit_cost', m.unit_cost::text, 'total_value', m.total_value::text, 'date', m.move_date),
       'skipped', now()
  from stock_moves m;

-- -----------------------------------------------------------------------------
-- Auditoria (muestra)
-- -----------------------------------------------------------------------------
insert into audit_log (company_id, user_id, occurred_at, entity_type, entity_id, action, changes, request_id, ip) values
  (null, :'u3'::uuid, timestamptz '2026-10-16 09:00+02', 'user', :'u3'::uuid, 'login', null, 'req-demo-0001', '192.0.2.10'),
  (:'c1'::uuid, :'u3'::uuid, timestamptz '2026-10-16 09:25+02', 'sales_invoice', pg_temp.sid('inv', 1), 'create',
     jsonb_build_object('status', jsonb_build_array(null, 'draft'), 'amount_total', jsonb_build_array(null, '5399.02')), 'req-demo-0002', '192.0.2.10'),
  (:'c1'::uuid, :'u3'::uuid, timestamptz '2026-10-16 09:30+02', 'sales_invoice', pg_temp.sid('inv', 1), 'confirm',
     jsonb_build_object('status', jsonb_build_array('draft', 'confirmed'), 'number', jsonb_build_array(null, 'FV-2026-0001')), 'req-demo-0003', '192.0.2.10'),
  (:'c1'::uuid, :'u5'::uuid, timestamptz '2026-10-15 16:00+02', 'sales_delivery', pg_temp.sid('del', 1), 'validate',
     jsonb_build_object('status', jsonb_build_array('draft', 'validated')), 'req-demo-0004', '192.0.2.20'),
  (:'c1'::uuid, :'u6'::uuid, timestamptz '2026-11-20 10:00+01', 'payment', pg_temp.sid('pay', 2), 'create',
     jsonb_build_object('amount', jsonb_build_array(null, '3000.00')), 'req-demo-0005', '192.0.2.30');
insert into audit_log (company_id, user_id, occurred_at, entity_type, entity_id, parent_entity_type, parent_entity_id, action, changes, request_id) values
  (:'c1'::uuid, :'u3'::uuid, timestamptz '2026-10-16 09:26+02', 'sales_invoice_line', pg_temp.sid('il', 1), 'sales_invoice', pg_temp.sid('inv', 1), 'create',
     jsonb_build_object('quantity', jsonb_build_array(null, '5.000000')), 'req-demo-0002');

commit;
