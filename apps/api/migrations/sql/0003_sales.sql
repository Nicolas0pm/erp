-- =============================================================================
-- Migracion 0003: ventas (presupuestos, pedidos, albaranes, facturas y rectificativas), reservas de stock,
-- cobros (FK de payment_allocations a sales_invoices, RC-21) y aplicacion de abonos (RC-23).
-- Bloques copiados de db/schema.sql salvo lo indicado:
--   * sales_quotes.reject_reason (RC-28, recomendacion (a)).
--   * credit_allocations (NUEVA, RC-23 opcion (a)): aplicacion de una rectificativa a su factura original.
-- Sin begin/commit: la transaccion la gestiona Alembic.
-- =============================================================================

create table sales_quotes (
  id               uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  series_id uuid not null,
  fiscal_year_id uuid not null,
  number_seq bigint not null,
  number text not null,
  partner_id       uuid not null,
  quote_date       date not null,
  valid_until      date not null,
  status           text not null default 'draft' check (status in ('draft', 'sent', 'accepted', 'rejected', 'cancelled')),
  reject_reason    text,                                       -- RC-28 (motivo de rechazo)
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
  salesperson_id   uuid references users (id) on delete restrict,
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
  foreign key (company_id, partner_id) references partners (company_id, id) on delete restrict,
  foreign key (company_id, payment_term_id) references payment_terms (company_id, id) on delete restrict,
  foreign key (company_id, payment_method_id) references payment_methods (company_id, id) on delete restrict,
  foreign key (company_id, partner_id, billing_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict,
  foreign key (company_id, partner_id, delivery_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict,
  check (valid_until >= quote_date)
);
create index ix_sales_quotes_list on sales_quotes (company_id, quote_date desc, id desc);
create index ix_sales_quotes_partner on sales_quotes (company_id, partner_id, quote_date desc);
create index ix_sales_quotes_status on sales_quotes (company_id, status, quote_date desc);

create table sales_quote_lines (
  id          uuid primary key default uuid_v7(),
  company_id  uuid not null,
  quote_id    uuid not null,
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
  unique (quote_id, line_no),
  foreign key (company_id, quote_id) references sales_quotes (company_id, id) on delete cascade,
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict
);
create index ix_sales_quote_lines_quote on sales_quote_lines (company_id, quote_id);
create index ix_sales_quote_lines_product on sales_quote_lines (company_id, product_id);

create table sales_quote_line_taxes (
  company_id uuid not null,
  line_id    uuid not null,
  tax_id     uuid not null,
  tax_scope  text not null default 'sale' check (tax_scope = 'sale'),
  tax_name   text not null,
  tax_rate   numeric(9,4) not null,
  primary key (line_id, tax_id),
  foreign key (company_id, line_id) references sales_quote_lines (company_id, id) on delete cascade,
  foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict
);
create index ix_sales_quote_line_taxes_tax on sales_quote_line_taxes (company_id, tax_id);

create table sales_orders (
  id              uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  series_id uuid not null,
  fiscal_year_id uuid not null,
  number_seq bigint not null,
  number text not null,
  partner_id      uuid not null,
  order_date      date not null,
  quote_id        uuid,
  warehouse_id    uuid not null,
  promised_date   date,
  status          text not null default 'draft' check (status in ('draft', 'confirmed', 'closed', 'cancelled')),
  delivery_status text not null default 'pending' check (delivery_status in ('pending', 'partial', 'delivered')),
  invoice_status  text not null default 'pending' check (invoice_status in ('pending', 'partial', 'invoiced')),
  cancel_reason   text,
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
  salesperson_id  uuid references users (id) on delete restrict,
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
  foreign key (company_id, quote_id) references sales_quotes (company_id, id) on delete restrict,
  foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict,
  check (status <> 'cancelled' or cancel_reason is not null)
);
create index ix_sales_orders_list on sales_orders (company_id, order_date desc, id desc);
create index ix_sales_orders_partner on sales_orders (company_id, partner_id, order_date desc);
create index ix_sales_orders_status on sales_orders (company_id, status, order_date desc);
create index ix_sales_orders_pending_delivery on sales_orders (company_id, promised_date)
  where status = 'confirmed' and delivery_status <> 'delivered';
create unique index ux_sales_orders_quote on sales_orders (company_id, quote_id) where quote_id is not null and status <> 'cancelled';

create table sales_order_lines (
  id            uuid primary key default uuid_v7(),
  company_id    uuid not null,
  order_id      uuid not null,
  quote_line_id uuid,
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
  qty_delivered numeric(18,6) not null default 0,
  qty_invoiced  numeric(18,6) not null default 0,
  unique (company_id, id),
  unique (order_id, line_no),
  foreign key (company_id, order_id) references sales_orders (company_id, id) on delete cascade,
  foreign key (company_id, quote_line_id) references sales_quote_lines (company_id, id) on delete restrict,
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict,
  check (qty_delivered >= 0 and qty_delivered <= quantity),     -- QUANTITY_EXCEEDS_PENDING
  check (qty_invoiced >= 0 and qty_invoiced <= quantity)
);
create index ix_sales_order_lines_order on sales_order_lines (company_id, order_id);
create index ix_sales_order_lines_product on sales_order_lines (company_id, product_id);
create index ix_sales_order_lines_quote_line on sales_order_lines (company_id, quote_line_id) where quote_line_id is not null;

create table sales_order_line_taxes (
  company_id uuid not null,
  line_id    uuid not null,
  tax_id     uuid not null,
  tax_scope  text not null default 'sale' check (tax_scope = 'sale'),
  tax_name   text not null,
  tax_rate   numeric(9,4) not null,
  primary key (line_id, tax_id),
  foreign key (company_id, line_id) references sales_order_lines (company_id, id) on delete cascade,
  foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict
);
create index ix_sales_order_line_taxes_tax on sales_order_line_taxes (company_id, tax_id);

create table sales_deliveries (
  id             uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  series_id uuid not null,
  fiscal_year_id uuid not null,
  number_seq bigint not null,
  number text not null,
  order_id       uuid not null,
  partner_id     uuid not null,
  warehouse_id   uuid not null,
  delivery_date  date not null,
  status         text not null default 'draft' check (status in ('draft', 'validated', 'cancelled')),
  delivery_address_id uuid,
  notes          text,
  validated_at   timestamptz,
  validated_by   uuid references users (id) on delete restrict,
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
  foreign key (company_id, order_id, partner_id) references sales_orders (company_id, id, partner_id) on delete restrict,
  foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict,
  foreign key (company_id, partner_id, delivery_address_id) references partner_addresses (company_id, partner_id, id) on delete restrict,
  check ((status = 'validated') = (validated_at is not null))
);
create index ix_sales_deliveries_list on sales_deliveries (company_id, delivery_date desc, id desc);
create index ix_sales_deliveries_order on sales_deliveries (company_id, order_id);
create index ix_sales_deliveries_partner on sales_deliveries (company_id, partner_id, delivery_date desc);
create index ix_sales_deliveries_status on sales_deliveries (company_id, status, delivery_date desc);

create table sales_delivery_lines (
  id            uuid primary key default uuid_v7(),
  company_id    uuid not null,
  delivery_id   uuid not null,
  line_no       integer not null check (line_no > 0),
  order_line_id uuid not null,
  product_id    uuid not null,
  uom_id        uuid not null,
  quantity      numeric(18,6) not null check (quantity > 0),       -- unidad de la linea
  quantity_base numeric(18,6) not null check (quantity_base > 0),  -- unidad base (la del movimiento)
  created_at    timestamptz not null default now(),
  updated_at    timestamptz not null default now(),
  unique (company_id, id),
  unique (delivery_id, line_no),
  foreign key (company_id, delivery_id) references sales_deliveries (company_id, id) on delete cascade,
  foreign key (company_id, order_line_id) references sales_order_lines (company_id, id) on delete restrict,
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict
);
create index ix_sales_delivery_lines_delivery on sales_delivery_lines (company_id, delivery_id);
create index ix_sales_delivery_lines_order_line on sales_delivery_lines (company_id, order_line_id);
create index ix_sales_delivery_lines_product on sales_delivery_lines (company_id, product_id);

create table sales_invoices (
  id                   uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  series_id            uuid,
  fiscal_year_id       uuid,
  number_seq           bigint,
  number               text,                  -- NULL en borrador; se asigna al confirmar (ADR-010)
  invoice_type         text not null default 'invoice' check (invoice_type in ('invoice', 'credit_note')),
  partner_id           uuid not null,
  invoice_date         date not null,
  due_date             date,
  status               text not null default 'draft' check (status in ('draft', 'confirmed')),
  payment_status       text not null default 'pending' check (payment_status in ('pending', 'partial', 'paid')),  -- overdue se calcula
  amount_residual      numeric(19,4) not null default 0 check (amount_residual >= 0),
  rectified_invoice_id uuid,
  rectification_reason text,
  confirmed_at         timestamptz,
  confirmed_by         uuid references users (id) on delete restrict,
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
  salesperson_id       uuid references users (id) on delete restrict,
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
  foreign key (company_id, rectified_invoice_id, partner_id)
    references sales_invoices (company_id, id, partner_id) on delete restrict,
  check ((number is null) = (number_seq is null) and (number is null) = (series_id is null)
         and (series_id is null) = (fiscal_year_id is null)),
  check ((status = 'draft') = (number is null)),
  check (status = 'draft' or (partner_snapshot is not null and confirmed_at is not null and due_date is not null)),
  check ((invoice_type = 'credit_note') = (rectified_invoice_id is not null)),
  check (invoice_type <> 'credit_note' or rectification_reason is not null),
  check (amount_residual <= amount_total),
  check (due_date is null or due_date >= invoice_date)
);
create index ix_sales_invoices_list on sales_invoices (company_id, invoice_date desc, id desc);
create index ix_sales_invoices_partner on sales_invoices (company_id, partner_id, invoice_date desc);
create index ix_sales_invoices_status on sales_invoices (company_id, status, invoice_date desc);
-- cuentas por cobrar abiertas (aging, KPI vencidas)
create index ix_sales_invoices_open on sales_invoices (company_id, partner_id, due_date)
  where status = 'confirmed' and amount_residual > 0;
create index ix_sales_invoices_rectified on sales_invoices (company_id, rectified_invoice_id) where rectified_invoice_id is not null;
create index ix_sales_invoices_number_trgm on sales_invoices using gin (number gin_trgm_ops);

create table sales_invoice_lines (
  id               uuid primary key default uuid_v7(),
  company_id       uuid not null,
  invoice_id       uuid not null,
  order_line_id    uuid,
  delivery_line_id uuid,
  rectified_line_id uuid,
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
  foreign key (company_id, invoice_id) references sales_invoices (company_id, id) on delete cascade,
  foreign key (company_id, order_line_id) references sales_order_lines (company_id, id) on delete restrict,
  foreign key (company_id, delivery_line_id) references sales_delivery_lines (company_id, id) on delete restrict,
  foreign key (company_id, rectified_line_id) references sales_invoice_lines (company_id, id) on delete restrict,
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict
);
create index ix_sales_invoice_lines_invoice on sales_invoice_lines (company_id, invoice_id);
create index ix_sales_invoice_lines_order_line on sales_invoice_lines (company_id, order_line_id) where order_line_id is not null;
create index ix_sales_invoice_lines_delivery_line on sales_invoice_lines (company_id, delivery_line_id) where delivery_line_id is not null;
create index ix_sales_invoice_lines_product on sales_invoice_lines (company_id, product_id);

-- impuestos aplicados por linea (instantanea nombre/tasa, R-10); invoice_id denormalizado para el trigger de inmutabilidad
create table sales_invoice_line_taxes (
  company_id uuid not null,
  invoice_id uuid not null,
  line_id    uuid not null,
  tax_id     uuid not null,
  tax_scope  text not null default 'sale' check (tax_scope = 'sale'),
  tax_name   text not null,
  tax_rate   numeric(9,4) not null,
  primary key (line_id, tax_id),
  foreign key (company_id, invoice_id, line_id) references sales_invoice_lines (company_id, invoice_id, id) on delete cascade,
  foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict
);
create index ix_sales_invoice_line_taxes_invoice on sales_invoice_line_taxes (company_id, invoice_id);
create index ix_sales_invoice_line_taxes_tax on sales_invoice_line_taxes (company_id, tax_id);

-- desglose del documento: base sumada por impuesto y cuota redondeada una vez (ADR-012)
create table sales_invoice_taxes (
  company_id  uuid not null,
  invoice_id  uuid not null,
  tax_id      uuid not null,
  tax_scope   text not null default 'sale' check (tax_scope = 'sale'),
  tax_name    text not null,
  tax_rate    numeric(9,4) not null,
  base_amount numeric(19,4) not null,
  tax_amount  numeric(19,4) not null,
  primary key (invoice_id, tax_id),
  foreign key (company_id, invoice_id) references sales_invoices (company_id, id) on delete cascade,
  foreign key (company_id, tax_id, tax_scope) references taxes (company_id, id, scope) on delete restrict
);
create index ix_sales_invoice_taxes_invoice on sales_invoice_taxes (company_id, invoice_id);
create index ix_sales_invoice_taxes_tax on sales_invoice_taxes (company_id, tax_id);

create table sales_invoice_installments (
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
  foreign key (company_id, invoice_id) references sales_invoices (company_id, id) on delete cascade,
  check (amount_residual <= amount)
);
create index ix_sales_invoice_installments_invoice on sales_invoice_installments (company_id, invoice_id);
-- aging de cobros: solo vencimientos con pendiente
create index ix_sales_invoice_installments_open on sales_invoice_installments (company_id, due_date)
  where amount_residual > 0;

-- Reservas de stock (RF-VEN-004). Una activa por linea de pedido.
create table stock_reservations (
  id            uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  order_line_id uuid not null,
  product_id    uuid not null,
  warehouse_id  uuid not null,
  quantity      numeric(18,6) not null check (quantity >= 0),
  status        text not null default 'active' check (status in ('active', 'consumed', 'released')),
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  foreign key (company_id, order_line_id) references sales_order_lines (company_id, id) on delete restrict,
  foreign key (company_id, product_id) references products (company_id, id) on delete restrict,
  foreign key (company_id, warehouse_id) references warehouses (company_id, id) on delete restrict,
  check (status <> 'active' or quantity > 0)
);
create unique index ux_stock_reservations_active_line on stock_reservations (company_id, order_line_id) where status = 'active';
create index ix_stock_reservations_stock on stock_reservations (company_id, product_id, warehouse_id) where status = 'active';

-- Cobros: la FK que la migracion 0002 dejo pendiente (RC-21)
alter table payment_allocations
  add constraint payment_allocations_sales_invoice_fk
  foreign key (company_id, sales_invoice_id, partner_id)
  references sales_invoices (company_id, id, partner_id) on delete restrict;

-- RC-23: una rectificativa confirmada se aplica a la factura original (baja su pendiente); el sobrante, si lo hay,
-- queda como saldo a favor del cliente en la propia rectificativa (amount_residual).
create table credit_allocations (
  id             uuid primary key default uuid_v7(),
  company_id     uuid not null,
  credit_note_id uuid not null,
  invoice_id     uuid not null,
  partner_id     uuid not null,
  amount         numeric(19,4) not null check (amount > 0),
  created_at     timestamptz not null default now(),
  created_by     uuid references users (id) on delete restrict,
  unique (company_id, id),
  unique (credit_note_id, invoice_id),
  foreign key (company_id, credit_note_id, partner_id) references sales_invoices (company_id, id, partner_id) on delete restrict,
  foreign key (company_id, invoice_id, partner_id) references sales_invoices (company_id, id, partner_id) on delete restrict,
  check (credit_note_id <> invoice_id)
);
create index ix_credit_allocations_invoice on credit_allocations (company_id, invoice_id);

-- updated_at automatico
do $$
declare
  t text;
begin
  foreach t in array array[
    'sales_quotes', 'sales_quote_lines', 'sales_orders', 'sales_order_lines',
    'sales_deliveries', 'sales_delivery_lines', 'sales_invoices', 'sales_invoice_lines', 'stock_reservations']
  loop
    execute format('create trigger trg_touch_updated_at before update on %I
                    for each row execute function fn_touch_updated_at()', t);
  end loop;
end $$;

-- R-09: facturas confirmadas y lineas de albaranes validados
create trigger trg_sales_invoices_guard before update or delete on sales_invoices
  for each row execute function fn_invoice_header_guard('strict');
create trigger trg_sales_invoice_lines_guard before insert or update or delete on sales_invoice_lines
  for each row execute function fn_child_guard('sales_invoices', 'invoice_id', 'none');
create trigger trg_sales_invoice_line_taxes_guard before insert or update or delete on sales_invoice_line_taxes
  for each row execute function fn_child_guard('sales_invoices', 'invoice_id', 'none');
create trigger trg_sales_invoice_taxes_guard before insert or update or delete on sales_invoice_taxes
  for each row execute function fn_child_guard('sales_invoices', 'invoice_id', 'none');
create trigger trg_sales_invoice_installments_guard before insert or update or delete on sales_invoice_installments
  for each row execute function fn_child_guard('sales_invoices', 'invoice_id', 'residual');
create trigger trg_sales_delivery_lines_guard before insert or update or delete on sales_delivery_lines
  for each row execute function fn_child_guard('sales_deliveries', 'delivery_id', 'none');

-- R-08: los documentos numerados no se borran
do $$
declare
  t text;
begin
  foreach t in array array['sales_quotes', 'sales_orders', 'sales_deliveries', 'sales_invoices']
  loop
    execute format('create trigger trg_no_delete_numbered before delete on %I
                    for each row execute function fn_no_delete_numbered()', t);
  end loop;
end $$;

-- Integridad de reservas: stock_levels.qty_reserved = suma de reservas activas (debe devolver 0 filas)
create or replace view v_reservation_integrity as
select l.company_id, l.product_id, l.warehouse_id, l.qty_reserved as level_reserved,
       coalesce(r.qty, 0) as reservations_qty
  from stock_levels l
  left join (select company_id, product_id, warehouse_id, sum(quantity) as qty
               from stock_reservations where status = 'active'
              group by company_id, product_id, warehouse_id) r
    on r.company_id = l.company_id and r.product_id = l.product_id and r.warehouse_id = l.warehouse_id
 where l.qty_reserved <> coalesce(r.qty, 0);

grant select, insert, update, delete on all tables in schema public to erp_app;
grant usage, select on all sequences in schema public to erp_app;
revoke truncate on all tables in schema public from erp_app;
