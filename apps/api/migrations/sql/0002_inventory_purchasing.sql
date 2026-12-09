-- =============================================================================
-- Migracion 0002: inventario (movimientos, saldos, coste medio, ajustes), compras
-- (ordenes, recepciones, facturas de proveedor) y tesoreria minima (pagos).
-- Generada a partir de db/schema.sql (bloques copiados SIN cambios salvo lo indicado):
--   * payment_allocations: sales_invoice_id queda como columna uuid NULLABLE SIN FK porque
--     sales_invoices no existe todavia (RC-21). La migracion de la Fase C (ventas) crea la
--     FK compuesta (company_id, sales_invoice_id, partner_id) -> sales_invoices.
--   * purchase_orders: se anade close_reason (RC-28, recomendacion (a)).
--   * supplier_invoices: serie, ejercicio y numero interno son NULL en borrador y se asignan al confirmar
--     (03 §5.3 y DELETE de borradores; con numero al crear el trigger fn_no_delete_numbered lo impediria).
--   * v_reservation_integrity y stock_reservations llegan con ventas (Fase C).
-- Sin begin/commit: la transaccion la gestiona Alembic.
-- =============================================================================

-- Funciones de guarda (inmutabilidad de facturas, documentos numerados)
-- Cabecera de factura confirmada: inmutable salvo residual/estado de cobro (R-09).
-- Argumento 'allow_cancel' (facturas de proveedor): permite confirmed -> cancelled (ADR-021.4).
create or replace function fn_invoice_header_guard() returns trigger
language plpgsql as $$
declare
  v_ignored text[] := array['amount_residual', 'payment_status', 'updated_at', 'updated_by', 'version'];
begin
  if tg_op = 'DELETE' then
    if old.status <> 'draft' then
      raise exception '% % no es borrador: DELETE no permitido', tg_table_name, old.id using errcode = 'ERP11';
    end if;
    return old;
  end if;
  if old.status = 'draft' then
    return new;
  end if;
  if tg_argv[0] = 'allow_cancel' and old.status = 'confirmed' and new.status = 'cancelled' then
    v_ignored := v_ignored || array['status', 'cancelled_at', 'cancelled_by', 'cancel_reason'];
  end if;
  if (to_jsonb(new) - v_ignored) is distinct from (to_jsonb(old) - v_ignored) then
    raise exception '% % esta confirmada: solo amount_residual/payment_status son modificables', tg_table_name, old.id
      using errcode = 'ERP11';
  end if;
  return new;
end $$;

-- Hijos (lineas, impuestos, vencimientos) de un documento que ya no es borrador.
-- tg_argv: [0] tabla padre, [1] columna FK al padre, [2] 'residual' permite UPDATE de amount_residual.
create or replace function fn_child_guard() returns trigger
language plpgsql as $$
declare
  v_row     jsonb;
  v_status  text;
  v_ignored text[] := array['amount_residual', 'updated_at'];
begin
  v_row := to_jsonb(case when tg_op = 'DELETE' then old else new end);
  execute format('select status from %I where id = $1', tg_argv[0])
    into v_status using (v_row ->> tg_argv[1])::uuid;
  if v_status is null or v_status = 'draft' then
    return case when tg_op = 'DELETE' then old else new end;
  end if;
  if tg_op = 'UPDATE' and tg_argv[2] = 'residual'
     and (to_jsonb(new) - v_ignored) = (to_jsonb(old) - v_ignored) then
    return new;
  end if;
  raise exception '% : el documento padre (%) ya no es borrador', tg_table_name, tg_argv[0]
    using errcode = 'ERP11';
end $$;

-- R-08: un documento numerado no se borra nunca (se anula)
create or replace function fn_no_delete_numbered() returns trigger
language plpgsql as $$
begin
  if old.number is not null then
    raise exception '% % esta numerado: no se borra, se anula', tg_table_name, old.number using errcode = 'ERP12';
  end if;
  return old;
end $$;
-- INVENTARIO
-- Coste medio ponderado por producto y empresa (ADR-011, SA-10)
create table product_costs (
  company_id uuid not null,
  product_id uuid not null,
  avg_cost   numeric(19,6) not null default 0 check (avg_cost >= 0),
  qty_total  numeric(18,6) not null default 0,          -- puede ser negativo si se permite
  updated_at timestamptz not null default now(),
  primary key (company_id, product_id),
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict
);

-- Saldo materializado producto x almacen (cache transaccional de SUM(stock_moves))
create table stock_levels (
  company_id   uuid not null,
  product_id   uuid not null,
  warehouse_id uuid not null,
  qty_on_hand  numeric(18,6) not null default 0,
  qty_reserved numeric(18,6) not null default 0 check (qty_reserved >= 0),
  updated_at   timestamptz not null default now(),
  primary key (company_id, product_id, warehouse_id),
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict
);
create index ix_stock_levels_warehouse on stock_levels (company_id, warehouse_id);
create index ix_stock_levels_negative on stock_levels (company_id) where qty_on_hand <= 0;

-- Movimientos INMUTABLES (R-09). Cantidad siempre positiva; el signo lo da el tipo.
create table stock_moves (
  id               uuid primary key default uuid_v7(),
  seq              bigint generated always as identity,        -- orden total estable (kardex)
  company_id       uuid not null,
  product_id       uuid not null,
  warehouse_id     uuid not null,
  move_type        text not null check (move_type in (
    'purchase_in', 'sale_out', 'adjustment_in', 'adjustment_out',
    'transfer_out', 'transfer_in', 'customer_return_in', 'supplier_return_out')),
  direction        smallint generated always as (
    case when move_type in ('purchase_in', 'adjustment_in', 'transfer_in', 'customer_return_in') then 1 else -1 end
  ) stored,
  quantity         numeric(18,6) not null check (quantity > 0),   -- unidad base
  unit_cost        numeric(19,6) not null check (unit_cost >= 0), -- moneda base
  total_value      numeric(19,4) not null check (total_value >= 0),
  avg_cost_after   numeric(19,6) not null check (avg_cost_after >= 0),
  move_date        date not null,
  source_type      text not null check (source_type in (
    'sales_delivery', 'purchase_receipt', 'inventory_adjustment',
    'stock_transfer', 'sales_return', 'supplier_return')),
  source_id        uuid not null,
  source_line_id   uuid,
  reversed_move_id uuid,
  created_at       timestamptz not null default now(),
  created_by       uuid references users (id) on delete restrict,
  unique (company_id, id),
  unique (seq),
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict,
  foreign key (company_id, reversed_move_id) references stock_moves (company_id, id) on delete restrict
);
create index ix_stock_moves_kardex on stock_moves (company_id, product_id, warehouse_id, move_date, seq);
create index ix_stock_moves_source on stock_moves (company_id, source_type, source_id);
create index ix_stock_moves_date on stock_moves (company_id, move_date desc, seq desc);
create unique index ux_stock_moves_reversed on stock_moves (company_id, reversed_move_id) where reversed_move_id is not null;
create index ix_stock_moves_warehouse on stock_moves (company_id, warehouse_id);

create table inventory_adjustments (
  id             uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  series_id      uuid not null,
  fiscal_year_id uuid not null,
  number_seq     bigint not null,
  number         text not null,
  warehouse_id   uuid not null,
  adjustment_date date not null,
  reason         text not null check (length(btrim(reason)) >= 3),
  status         text not null default 'draft' check (status in ('draft', 'confirmed', 'cancelled')),
  notes          text,
  confirmed_at   timestamptz,
  confirmed_by   uuid references users (id) on delete restrict,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, series_id, number),
  unique (company_id, series_id, fiscal_year_id, number_seq),
  foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict,
  foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict,
  foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict,
  check ((status = 'confirmed') = (confirmed_at is not null))
);
create index ix_inventory_adjustments_list on inventory_adjustments (company_id, adjustment_date desc, id desc);
create index ix_inventory_adjustments_status on inventory_adjustments (company_id, status, adjustment_date desc);
create index ix_inventory_adjustments_wh on inventory_adjustments (company_id, warehouse_id);

create table inventory_adjustment_lines (
  id             uuid primary key default uuid_v7(),
  company_id     uuid not null,
  adjustment_id  uuid not null,
  line_no        integer not null check (line_no > 0),
  product_id     uuid not null,
  quantity_delta numeric(18,6) not null check (quantity_delta <> 0),   -- con signo
  unit_cost      numeric(19,6) check (unit_cost is null or unit_cost >= 0),
  note           text,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),
  unique (company_id, id),
  unique (adjustment_id, line_no),
  unique (adjustment_id, product_id),
  foreign key (company_id, adjustment_id) references inventory_adjustments (company_id, id) on delete cascade,
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  check (unit_cost is null or quantity_delta > 0)
);
create index ix_inventory_adjustment_lines_adj on inventory_adjustment_lines (company_id, adjustment_id);
create index ix_inventory_adjustment_lines_product on inventory_adjustment_lines (company_id, product_id);

-- COMPRAS
create table purchase_orders (
  id             uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  series_id uuid not null,
  fiscal_year_id uuid not null,
  number_seq bigint not null,
  number text not null,
  partner_id     uuid not null,
  order_date     date not null,
  warehouse_id   uuid not null,
  expected_date  date,
  status         text not null default 'draft' check (status in
                   ('draft', 'confirmed', 'received_partial', 'received', 'closed', 'cancelled')),
  cancel_reason  text,
  close_reason   text,                                -- RC-28: motivo de cierre manual
  currency_code char(3) not null references currencies (code),
  exchange_rate numeric(19,6) not null default 1 check (exchange_rate > 0),
  prices_include_tax boolean not null,
  payment_term_id uuid,
  payment_method_id uuid,
  billing_address_id uuid,
  delivery_address_id uuid,
  notes text,
  internal_notes text,
  partner_snapshot jsonb,
  amount_net numeric(19,4) not null default 0,
  amount_tax numeric(19,4) not null default 0,
  amount_total numeric(19,4) not null default 0,
  check (amount_total = amount_net + amount_tax),
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, id, partner_id),
  unique (company_id, series_id, number),
  unique (company_id, series_id, fiscal_year_id, number_seq),
  foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict,
  foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict,
  foreign key (company_id, partner_id) references partners (company_id, id) on delete restrict,
  foreign key (company_id, payment_term_id) references payment_terms (company_id, id) on delete restrict,
  foreign key (company_id, payment_method_id) references payment_methods (company_id, id) on delete restrict,
  foreign key (company_id, partner_id, billing_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict,
  foreign key (company_id, partner_id, delivery_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict,
  foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict,
  check (status <> 'cancelled' or cancel_reason is not null)
);
create index ix_purchase_orders_list on purchase_orders (company_id, order_date desc, id desc);
create index ix_purchase_orders_partner on purchase_orders (company_id, partner_id, order_date desc);
create index ix_purchase_orders_status on purchase_orders (company_id, status, order_date desc);
create index ix_purchase_orders_incoming on purchase_orders (company_id, expected_date)
  where status in ('confirmed', 'received_partial');

create table purchase_order_lines (
  id           uuid primary key default uuid_v7(),
  company_id   uuid not null,
  order_id     uuid not null,
  line_no integer not null check (line_no > 0),
  product_id uuid,
  description text not null,
  quantity numeric(18,6) not null check (quantity > 0),
  uom_id uuid not null,
  unit_price numeric(19,6) not null check (unit_price >= 0),
  discount_pct numeric(9,4) not null default 0 check (discount_pct between 0 and 100),
  line_net numeric(19,4) not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  qty_received numeric(18,6) not null default 0,
  qty_invoiced numeric(18,6) not null default 0,
  unique (company_id, id),
  unique (order_id, line_no),
  foreign key (company_id, order_id) references purchase_orders (company_id, id) on delete cascade,
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict,
  check (qty_received >= 0 and qty_received <= quantity),
  check (qty_invoiced >= 0 and qty_invoiced <= quantity)
);
create index ix_purchase_order_lines_order on purchase_order_lines (company_id, order_id);
create index ix_purchase_order_lines_product on purchase_order_lines (company_id, product_id);

create table purchase_order_line_taxes (
  company_id uuid not null,
  line_id    uuid not null,
  tax_id     uuid not null,
  tax_scope  text not null default 'purchase' check (tax_scope = 'purchase'),
  tax_name   text not null,
  tax_rate   numeric(9,4) not null,
  primary key (line_id, tax_id),
  foreign key (company_id, line_id) references purchase_order_lines (company_id, id) on delete cascade,
  foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict
);
create index ix_purchase_order_line_taxes_tax on purchase_order_line_taxes (company_id, tax_id);

create table purchase_receipts (
  id                     uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  series_id uuid not null,
  fiscal_year_id uuid not null,
  number_seq bigint not null,
  number text not null,
  order_id               uuid not null,
  partner_id             uuid not null,
  warehouse_id           uuid not null,
  receipt_date           date not null,
  supplier_delivery_note text,
  status                 text not null default 'draft' check (status in ('draft', 'validated', 'cancelled')),
  notes                  text,
  validated_at           timestamptz,
  validated_by           uuid references users (id) on delete restrict,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, series_id, number),
  unique (company_id, series_id, fiscal_year_id, number_seq),
  foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict,
  foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict,
  foreign key (company_id, order_id, partner_id) references purchase_orders (company_id, id, partner_id) on delete restrict,
  foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict,
  check ((status = 'validated') = (validated_at is not null))
);
create index ix_purchase_receipts_list on purchase_receipts (company_id, receipt_date desc, id desc);
create index ix_purchase_receipts_order on purchase_receipts (company_id, order_id);
create index ix_purchase_receipts_partner on purchase_receipts (company_id, partner_id, receipt_date desc);
create index ix_purchase_receipts_status on purchase_receipts (company_id, status, receipt_date desc);

create table purchase_receipt_lines (
  id            uuid primary key default uuid_v7(),
  company_id    uuid not null,
  receipt_id    uuid not null,
  line_no       integer not null check (line_no > 0),
  order_line_id uuid not null,
  product_id    uuid not null,
  uom_id        uuid not null,
  quantity      numeric(18,6) not null check (quantity > 0),
  quantity_base numeric(18,6) not null check (quantity_base > 0),
  unit_cost     numeric(19,6) not null check (unit_cost >= 0),   -- moneda base, unidad base, neto de descuento, sin impuestos
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  unique (company_id, id),
  unique (receipt_id, line_no),
  foreign key (company_id, receipt_id) references purchase_receipts (company_id, id) on delete cascade,
  foreign key (company_id, order_line_id) references purchase_order_lines (company_id, id) on delete restrict,
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict
);
create index ix_purchase_receipt_lines_receipt on purchase_receipt_lines (company_id, receipt_id);
create index ix_purchase_receipt_lines_order_line on purchase_receipt_lines (company_id, order_line_id);
create index ix_purchase_receipt_lines_product on purchase_receipt_lines (company_id, product_id);

create table supplier_invoices (
  id                      uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  series_id uuid,                                    -- DESVIACION (03 §5.3): se numera al confirmar, como ventas
  fiscal_year_id uuid,
  number_seq bigint,
  number text,                                       -- numero interno, asignado al confirmar (NULL en borrador)
  supplier_invoice_number text not null check (length(btrim(supplier_invoice_number)) > 0),
  partner_id              uuid not null,
  invoice_date            date not null,
  due_date                date,
  status                  text not null default 'draft' check (status in ('draft', 'confirmed', 'cancelled')),
  payment_status          text not null default 'pending' check (payment_status in ('pending', 'partial', 'paid')),
  amount_residual         numeric(19,4) not null default 0 check (amount_residual >= 0),
  confirmed_at            timestamptz,
  confirmed_by            uuid references users (id) on delete restrict,
  cancelled_at            timestamptz,
  cancelled_by            uuid references users (id) on delete restrict,
  cancel_reason           text,
  currency_code char(3) not null references currencies (code),
  exchange_rate numeric(19,6) not null default 1 check (exchange_rate > 0),
  prices_include_tax boolean not null,
  payment_term_id uuid,
  payment_method_id uuid,
  billing_address_id uuid,
  delivery_address_id uuid,
  notes text,
  internal_notes text,
  partner_snapshot jsonb,
  amount_net numeric(19,4) not null default 0,
  amount_tax numeric(19,4) not null default 0,
  amount_total numeric(19,4) not null default 0,
  check (amount_total = amount_net + amount_tax),
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, id, partner_id),
  unique (company_id, series_id, number),
  unique (company_id, series_id, fiscal_year_id, number_seq),
  foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict,
  foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict,
  foreign key (company_id, partner_id) references partners (company_id, id) on delete restrict,
  foreign key (company_id, payment_term_id) references payment_terms (company_id, id) on delete restrict,
  foreign key (company_id, payment_method_id) references payment_methods (company_id, id) on delete restrict,
  foreign key (company_id, partner_id, billing_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict,
  foreign key (company_id, partner_id, delivery_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict,
  check (status = 'draft' or (partner_snapshot is not null and confirmed_at is not null and due_date is not null)),
  check ((status = 'draft') = (number is null)),
  check ((status = 'cancelled') = (cancelled_at is not null)),
  check (amount_residual <= amount_total),
  check (due_date is null or due_date >= invoice_date)
);
-- RF-COM-008 / R-13: mismo numero de proveedor solo una vez entre las confirmadas
create unique index ux_supplier_invoices_number on supplier_invoices
  (company_id, partner_id, lower(btrim(supplier_invoice_number))) where status = 'confirmed';
create index ix_supplier_invoices_dup_check on supplier_invoices (company_id, partner_id, lower(btrim(supplier_invoice_number)));
create index ix_supplier_invoices_list on supplier_invoices (company_id, invoice_date desc, id desc);
create index ix_supplier_invoices_partner on supplier_invoices (company_id, partner_id, invoice_date desc);
create index ix_supplier_invoices_status on supplier_invoices (company_id, status, invoice_date desc);
create index ix_supplier_invoices_open on supplier_invoices (company_id, partner_id, due_date)
  where status = 'confirmed' and amount_residual > 0;

create table supplier_invoice_lines (
  id                uuid primary key default uuid_v7(),
  company_id        uuid not null,
  invoice_id        uuid not null,
  order_line_id     uuid,
  receipt_line_id   uuid,
  line_no integer not null check (line_no > 0),
  product_id uuid,
  description text not null,
  quantity numeric(18,6) not null check (quantity > 0),
  uom_id uuid not null,
  unit_price numeric(19,6) not null check (unit_price >= 0),
  discount_pct numeric(9,4) not null default 0 check (discount_pct between 0 and 100),
  line_net numeric(19,4) not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (company_id, id),
  unique (company_id, invoice_id, id),
  unique (invoice_id, line_no),
  foreign key (company_id, invoice_id) references supplier_invoices (company_id, id) on delete cascade,
  foreign key (company_id, order_line_id) references purchase_order_lines (company_id, id) on delete restrict,
  foreign key (company_id, receipt_line_id) references purchase_receipt_lines (company_id, id) on delete restrict,
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict
);
create index ix_supplier_invoice_lines_invoice on supplier_invoice_lines (company_id, invoice_id);
create index ix_supplier_invoice_lines_order_line on supplier_invoice_lines (company_id, order_line_id) where order_line_id is not null;
create index ix_supplier_invoice_lines_receipt_line on supplier_invoice_lines (company_id, receipt_line_id) where receipt_line_id is not null;
create index ix_supplier_invoice_lines_product on supplier_invoice_lines (company_id, product_id);

create table supplier_invoice_line_taxes (
  company_id uuid not null,
  invoice_id uuid not null,
  line_id    uuid not null,
  tax_id     uuid not null,
  tax_scope  text not null default 'purchase' check (tax_scope = 'purchase'),
  tax_name   text not null,
  tax_rate   numeric(9,4) not null,
  primary key (line_id, tax_id),
  foreign key (company_id, invoice_id, line_id) references supplier_invoice_lines (company_id, invoice_id, id) on delete cascade,
  foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict
);
create index ix_supplier_invoice_line_taxes_invoice on supplier_invoice_line_taxes (company_id, invoice_id);
create index ix_supplier_invoice_line_taxes_tax on supplier_invoice_line_taxes (company_id, tax_id);

create table supplier_invoice_taxes (
  company_id  uuid not null,
  invoice_id  uuid not null,
  tax_id      uuid not null,
  tax_scope   text not null default 'purchase' check (tax_scope = 'purchase'),
  tax_name    text not null,
  tax_rate    numeric(9,4) not null,
  base_amount numeric(19,4) not null,
  tax_amount  numeric(19,4) not null,
  primary key (invoice_id, tax_id),
  foreign key (company_id, invoice_id) references supplier_invoices (company_id, id) on delete cascade,
  foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict
);
create index ix_supplier_invoice_taxes_invoice on supplier_invoice_taxes (company_id, invoice_id);
create index ix_supplier_invoice_taxes_tax on supplier_invoice_taxes (company_id, tax_id);

create table supplier_invoice_installments (
  id              uuid primary key default uuid_v7(),
  company_id      uuid not null,
  invoice_id      uuid not null,
  seq             smallint not null check (seq > 0),
  due_date        date not null,
  amount          numeric(19,4) not null check (amount > 0),
  amount_residual numeric(19,4) not null check (amount_residual >= 0),
  updated_at      timestamptz not null default now(),
  unique (company_id, id),
  unique (invoice_id, seq),
  foreign key (company_id, invoice_id) references supplier_invoices (company_id, id) on delete cascade,
  check (amount_residual <= amount)
);
create index ix_supplier_invoice_installments_invoice on supplier_invoice_installments (company_id, invoice_id);
create index ix_supplier_invoice_installments_open on supplier_invoice_installments (company_id, due_date)
  where amount_residual > 0;

-- TESORERIA MINIMA
create table payments (
  id             uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  series_id uuid not null,
  fiscal_year_id uuid not null,
  number_seq bigint not null,
  number text not null,
  direction      text not null check (direction in ('inbound', 'outbound')),
  partner_id     uuid not null,
  payment_date   date not null,
  amount         numeric(19,4) not null check (amount > 0),
  currency_code  char(3) not null references currencies (code),
  exchange_rate  numeric(19,6) not null default 1 check (exchange_rate > 0),
  payment_method_id uuid not null,
  reference      text,
  notes          text,
  status         text not null default 'posted' check (status in ('posted', 'cancelled')),
  bank_account_id uuid,                       -- F2: FK a bank_accounts (sin FK hasta entonces)
  cancelled_at   timestamptz,
  cancelled_by   uuid references users (id) on delete restrict,
  cancel_reason  text,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, id, direction, partner_id),
  unique (company_id, series_id, number),
  unique (company_id, series_id, fiscal_year_id, number_seq),
  foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict,
  foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict,
  foreign key (company_id, partner_id) references partners (company_id, id) on delete restrict,
  foreign key (company_id, payment_method_id) references payment_methods (company_id, id) on delete restrict,
  check ((status = 'cancelled') = (cancelled_at is not null))
);
create index ix_payments_list on payments (company_id, payment_date desc, id desc);
create index ix_payments_partner on payments (company_id, partner_id, payment_date desc);
create index ix_payments_status on payments (company_id, direction, status, payment_date desc);

-- Dos FKs reales en vez de (document_type, document_id) polimorfico (ver 06-modelo-datos, Incoherencias).
-- Direccion y tercero del pago deben coincidir con los de la factura: lo garantizan las FKs compuestas.
create table payment_allocations (
  id                  uuid primary key default uuid_v7(),
  company_id          uuid not null,
  payment_id          uuid not null,
  direction           text not null check (direction in ('inbound', 'outbound')),
  partner_id          uuid not null,
  sales_invoice_id    uuid,
  supplier_invoice_id uuid,
  amount              numeric(19,4) not null check (amount > 0),
  created_at          timestamptz not null default now(),
  created_by          uuid references users (id) on delete restrict,
  unique (company_id, id),
  foreign key (company_id, payment_id, direction, partner_id)
    references payments (company_id, id, direction, partner_id) on delete restrict,
  -- FK a sales_invoices (company_id, id, partner_id): se crea en la migracion de ventas (RC-21)
  foreign key (company_id, supplier_invoice_id, partner_id)
    references supplier_invoices (company_id, id, partner_id) on delete restrict,
  check ((direction = 'inbound' and sales_invoice_id is not null and supplier_invoice_id is null)
      or (direction = 'outbound' and supplier_invoice_id is not null and sales_invoice_id is null))
);
create index ix_payment_allocations_payment on payment_allocations (company_id, payment_id);
create index ix_payment_allocations_sales on payment_allocations (company_id, sales_invoice_id) where sales_invoice_id is not null;
create index ix_payment_allocations_supplier on payment_allocations (company_id, supplier_invoice_id) where supplier_invoice_id is not null;
create unique index ux_payment_allocations_sales on payment_allocations (payment_id, sales_invoice_id) where sales_invoice_id is not null;
create unique index ux_payment_allocations_supplier on payment_allocations (payment_id, supplier_invoice_id) where supplier_invoice_id is not null;

-- FUNCION DE STOCK
-- Registro de movimiento de stock + saldo + coste medio ponderado (ADR-011, SA-10).
-- El llamante debe invocar en orden de product_id cuando haya varias lineas (evita interbloqueos).
create or replace function fn_record_stock_move(
  p_company uuid, p_product uuid, p_warehouse uuid, p_move_type text, p_quantity numeric,
  p_unit_cost numeric, p_move_date date, p_source_type text, p_source_id uuid,
  p_source_line_id uuid, p_user uuid, p_reversed_move_id uuid default null
) returns uuid
language plpgsql as $$
declare
  v_in        boolean := p_move_type in ('purchase_in', 'adjustment_in', 'transfer_in', 'customer_return_in');
  v_transfer  boolean := p_move_type in ('transfer_in', 'transfer_out');
  v_avg       numeric(19,6);
  v_qty_total numeric(18,6);
  v_unit      numeric(19,6);
  v_new_avg   numeric(19,6);
  v_signed    numeric(18,6);
  v_id        uuid := uuid_v7();
begin
  if p_quantity is null or p_quantity <= 0 then
    raise exception 'La cantidad del movimiento debe ser positiva' using errcode = 'ERP30';
  end if;
  v_signed := case when v_in then p_quantity else -p_quantity end;

  -- el coste inicial sale del coste estandar del producto
  insert into product_costs (company_id, product_id, avg_cost)
  select p.company_id, p.id, p.standard_cost
    from products p where p.company_id = p_company and p.id = p_product
  on conflict (company_id, product_id) do nothing;

  insert into stock_levels (company_id, product_id, warehouse_id)
  values (p_company, p_product, p_warehouse)
  on conflict (company_id, product_id, warehouse_id) do nothing;

  select c.avg_cost, c.qty_total into v_avg, v_qty_total
    from product_costs c where c.company_id = p_company and c.product_id = p_product
     for update;
  if not found then
    raise exception 'Producto % no existe en la empresa', p_product using errcode = 'ERP31';
  end if;

  perform 1 from stock_levels l
   where l.company_id = p_company and l.product_id = p_product and l.warehouse_id = p_warehouse
     for update;

  if v_in then
    v_unit := coalesce(p_unit_cost, v_avg);
    if v_transfer then
      v_new_avg := v_avg;                               -- las transferencias no cambian el coste
    elsif v_qty_total > 0 then
      v_new_avg := round((v_qty_total * v_avg + p_quantity * v_unit) / (v_qty_total + p_quantity), 6);
    else
      v_new_avg := v_unit;
    end if;
  else
    v_unit := v_avg;                                    -- salida: coste medio vigente
    v_new_avg := v_avg;
  end if;

  if not v_transfer then
    update product_costs c
       set avg_cost = v_new_avg, qty_total = c.qty_total + v_signed, updated_at = now()
     where c.company_id = p_company and c.product_id = p_product;
  end if;

  insert into stock_moves (id, company_id, product_id, warehouse_id, move_type, quantity,
                           unit_cost, total_value, avg_cost_after, move_date, source_type,
                           source_id, source_line_id, reversed_move_id, created_by)
  values (v_id, p_company, p_product, p_warehouse, p_move_type, p_quantity,
          v_unit, round(p_quantity * v_unit, 4), v_new_avg, p_move_date, p_source_type,
          p_source_id, p_source_line_id, p_reversed_move_id, p_user);

  -- el trigger fn_check_stock_level rechaza saldo negativo si el almacen no lo permite (RF-INV-012)
  update stock_levels l
     set qty_on_hand = l.qty_on_hand + v_signed, updated_at = now()
   where l.company_id = p_company and l.product_id = p_product and l.warehouse_id = p_warehouse;

  return v_id;
end $$;

-- TRIGGERS
do $$
declare
  t text;
begin
  foreach t in array array[
    'inventory_adjustments', 'inventory_adjustment_lines',
    'purchase_orders', 'purchase_order_lines', 'purchase_receipts', 'purchase_receipt_lines',
    'supplier_invoices', 'supplier_invoice_lines', 'payments']
  loop
    execute format('create trigger trg_touch_updated_at before update on %I
                    for each row execute function fn_touch_updated_at()', t);
  end loop;
end $$;

-- R-09: append-only (stock_moves; audit_log y domain_events ya los protege la migracion 0001)
create trigger trg_stock_moves_immutable before update or delete on stock_moves
  for each row execute function fn_forbid_mutation();
create trigger trg_stock_moves_no_truncate before truncate on stock_moves
  for each statement execute function fn_forbid_mutation();

-- Un movimiento solo puede ser de un producto almacenable
create or replace function fn_check_stock_move() returns trigger
language plpgsql as $$
begin
  if not exists (select 1 from products p
                  where p.company_id = new.company_id and p.id = new.product_id and p.type = 'storable') then
    raise exception 'El producto % no es almacenable', new.product_id using errcode = 'ERP32';
  end if;
  return new;
end $$;
create trigger trg_stock_moves_check before insert on stock_moves
  for each row execute function fn_check_stock_move();

-- RF-INV-012: sin stock negativo salvo almacen con allow_negative_stock
create or replace function fn_check_stock_level() returns trigger
language plpgsql as $$
begin
  if new.qty_on_hand < 0 and not exists (
       select 1 from warehouses w
        where w.company_id = new.company_id and w.id = new.warehouse_id and w.allow_negative_stock) then
    raise exception 'INSUFFICIENT_STOCK: producto % almacen % quedaria en %',
      new.product_id, new.warehouse_id, new.qty_on_hand using errcode = 'ERP03';
  end if;
  return new;
end $$;
create trigger trg_stock_levels_check before insert or update of qty_on_hand on stock_levels
  for each row execute function fn_check_stock_level();

-- R-09: facturas de proveedor confirmadas (las de venta llegan con la migracion de ventas)
create trigger trg_supplier_invoices_guard before update or delete on supplier_invoices
  for each row execute function fn_invoice_header_guard('allow_cancel');
create trigger trg_supplier_invoice_lines_guard before insert or update or delete on supplier_invoice_lines
  for each row execute function fn_child_guard('supplier_invoices', 'invoice_id', 'none');
create trigger trg_supplier_invoice_line_taxes_guard before insert or update or delete on supplier_invoice_line_taxes
  for each row execute function fn_child_guard('supplier_invoices', 'invoice_id', 'none');
create trigger trg_supplier_invoice_taxes_guard before insert or update or delete on supplier_invoice_taxes
  for each row execute function fn_child_guard('supplier_invoices', 'invoice_id', 'none');
create trigger trg_supplier_invoice_installments_guard before insert or update or delete on supplier_invoice_installments
  for each row execute function fn_child_guard('supplier_invoices', 'invoice_id', 'residual');

-- lineas de recepciones validadas
create trigger trg_purchase_receipt_lines_guard before insert or update or delete on purchase_receipt_lines
  for each row execute function fn_child_guard('purchase_receipts', 'receipt_id', 'none');

-- R-08: los documentos numerados no se borran
do $$
declare
  t text;
begin
  foreach t in array array[
    'purchase_orders', 'purchase_receipts', 'supplier_invoices',
    'inventory_adjustments', 'payments']
  loop
    execute format('create trigger trg_no_delete_numbered before delete on %I
                    for each row execute function fn_no_delete_numbered()', t);
  end loop;
end $$;

-- Vistas de integridad (RF-INV-004; GET /inventory/integrity-check). Deben devolver 0 filas.
create or replace view v_stock_integrity as
select company_id, product_id, warehouse_id,
       coalesce(l.qty_on_hand, 0) as level_qty,
       coalesce(m.moves_qty, 0)   as moves_qty
  from stock_levels l
  full join (select company_id, product_id, warehouse_id, sum(quantity * direction) as moves_qty
               from stock_moves group by company_id, product_id, warehouse_id) m
 using (company_id, product_id, warehouse_id)
 where coalesce(l.qty_on_hand, 0) <> coalesce(m.moves_qty, 0);

create or replace view v_cost_integrity as
select c.company_id, c.product_id, c.qty_total as cost_qty,
       coalesce(m.moves_qty, 0) as moves_qty
  from product_costs c
  left join (select company_id, product_id, sum(quantity * direction) as moves_qty
               from stock_moves where move_type not in ('transfer_in', 'transfer_out')
              group by company_id, product_id) m
    on m.company_id = c.company_id and m.product_id = c.product_id
 where c.qty_total <> coalesce(m.moves_qty, 0);

-- Permisos del rol de aplicacion (minimo privilegio, R-09)
grant select, insert, update, delete on all tables in schema public to erp_app;
grant usage, select on all sequences in schema public to erp_app;
revoke update, delete, truncate on stock_moves from erp_app;
revoke truncate on all tables in schema public from erp_app;
