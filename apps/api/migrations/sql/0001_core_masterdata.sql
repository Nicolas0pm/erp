-- =============================================================================
-- Migracion 0001: nucleo + maestros + almacenes + ajustes de empresa.
-- Generada a partir de db/schema.sql (referencia; ver docs/06-modelo-datos.md §9 y
-- docs/02-arquitectura.md §4): los bloques se copian SIN cambios. Las tablas de inventario
-- (movimientos, saldos), ventas, compras y tesoreria llegan en las migraciones de sus sprints.
-- Sin begin/commit: la transaccion la gestiona Alembic.
-- =============================================================================

create extension if not exists pg_trgm;      -- busqueda q (R-12)
create extension if not exists btree_gist;   -- exclusion de ejercicios solapados

-- -----------------------------------------------------------------------------
-- Rol de aplicacion (sin login aqui; en dev lo activa db/docker-init/03-app-login.sh,
-- en Neon se crea desde la consola y se le concede este rol o se reutiliza el nombre).
-- No es propietario de nada y no tiene DROP/TRUNCATE/DDL (R-09).
-- -----------------------------------------------------------------------------
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'erp_app') then
    create role erp_app nologin;
  end if;
end $$;

-- Funciones base

-- UUIDv7 (R-01). El backend los genera; esta funcion es el DEFAULT de respaldo
-- (PostgreSQL 17 no trae uuidv7() nativo; llega en 18). 48 bits de ms + version 7.
create or replace function uuid_v7() returns uuid
language sql volatile parallel safe as $$
  select encode(
    set_bit(
      set_bit(
        overlay(uuid_send(gen_random_uuid())
                placing substring(int8send((extract(epoch from clock_timestamp()) * 1000)::bigint) from 3)
                from 1 for 6),
        52, 1),
      53, 1),
    'hex')::uuid
$$;

-- updated_at automatico (la columna version la incrementa SQLAlchemy con version_id_col)
create or replace function fn_touch_updated_at() returns trigger
language plpgsql as $$
begin
  if new is distinct from old then
    new.updated_at := now();
  end if;
  return new;
end $$;

-- Tablas append-only: bloquea UPDATE/DELETE/TRUNCATE (R-09)
create or replace function fn_forbid_mutation() returns trigger
language plpgsql as $$
begin
  raise exception '% es append-only: % no permitido', tg_table_name, tg_op
    using errcode = 'ERP10';
end $$;

-- domain_events: solo se pueden tocar las columnas de procesamiento
create or replace function fn_domain_events_guard() returns trigger
language plpgsql as $$
declare
  v_ignored text[] := array['accounting_status', 'processed_at', 'error_message'];
begin
  if tg_op = 'DELETE' then
    raise exception 'domain_events es append-only: DELETE no permitido' using errcode = 'ERP10';
  end if;
  if (to_jsonb(new) - v_ignored) is distinct from (to_jsonb(old) - v_ignored) then
    raise exception 'domain_events: solo se pueden modificar columnas de procesamiento' using errcode = 'ERP10';
  end if;
  return new;
end $$;

-- Nucleo

create table currencies (
  code     char(3) primary key check (code ~ '^[A-Z]{3}$'),
  name     text not null,
  symbol   text not null,
  decimals smallint not null default 2 check (decimals between 0 and 6)
);

create table users (
  id                 uuid primary key default uuid_v7(),
  email              text not null check (email = lower(email) and position('@' in email) > 1),
  name               text not null check (length(btrim(name)) > 0),
  password_hash      text not null,
  is_active          boolean not null default true,
  failed_login_count integer not null default 0 check (failed_login_count >= 0),
  locked_until       timestamptz,
  last_login_at      timestamptz,
  locale             text not null default 'es-ES',
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1)
);
create unique index ux_users_email on users (email);

create table companies (
  id                        uuid primary key default uuid_v7(),
  legal_name                text not null check (length(btrim(legal_name)) > 0),
  trade_name                text,
  tax_id                    text not null,
  street                    text,
  street2                   text,
  city                      text,
  postal_code               text,
  province                  text,
  country_code              char(2) check (country_code ~ '^[A-Z]{2}$'),
  email                     text,
  phone                     text,
  base_currency_code        char(3) not null references currencies (code),
  fiscal_year_start_month   smallint not null default 1 check (fiscal_year_start_month between 1 and 12),
  timezone                  text not null default 'Europe/Madrid',
  locale                    text not null default 'es-ES',
  date_format               text not null default 'DD/MM/YYYY',
  logo                      bytea check (octet_length(logo) <= 524288),   -- <= 512 KB (RF-NUC-004)
  logo_mime                 text check (logo_mime in ('image/png', 'image/jpeg', 'image/svg+xml')),
  is_active                 boolean not null default true,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  check ((logo is null) = (logo_mime is null))
);
create unique index ux_companies_tax_id on companies (tax_id);

-- Catalogo global de permisos, sembrado desde el codigo (R-02)
create table permissions (
  code      text primary key check (code ~ '^[a-z_]+\.[a-z_]+\.[a-z_]+$'),
  module    text not null,
  resource  text not null,
  action    text not null,
  label_key text not null,
  check (code = module || '.' || resource || '.' || action)
);

create table roles (
  id          uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  name        text not null check (length(btrim(name)) > 0),
  description text,
  is_system   boolean not null default false,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, name)
);

create table role_permissions (
  company_id      uuid not null,
  role_id         uuid not null,
  permission_code text not null references permissions (code) on delete restrict,
  primary key (role_id, permission_code),
  foreign key (company_id, role_id) references roles (company_id, id) on delete cascade
);
create index ix_role_permissions_company on role_permissions (company_id, role_id);

create table user_company_memberships (
  id         uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  user_id    uuid not null references users (id) on delete restrict,
  is_default boolean not null default false,
  is_active  boolean not null default true,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, user_id)
);
create unique index ux_memberships_one_default on user_company_memberships (user_id) where is_default;

create table membership_roles (
  company_id    uuid not null,
  membership_id uuid not null,
  role_id       uuid not null,
  primary key (membership_id, role_id),
  foreign key (company_id, membership_id) references user_company_memberships (company_id, id) on delete cascade,
  foreign key (company_id, role_id) references roles (company_id, id) on delete restrict
);
create index ix_membership_roles_role on membership_roles (company_id, role_id);

-- Sesiones de servidor (ADR-006). Global (R-02). Solo se guarda el SHA-256 del token.
create table sessions (
  id                  uuid primary key default uuid_v7(),
  token_hash          bytea not null check (octet_length(token_hash) = 32),
  user_id             uuid not null references users (id) on delete cascade,
  active_company_id   uuid,
  created_at          timestamptz not null default now(),
  last_seen_at        timestamptz not null default now(),
  -- expires_at = caducidad por INACTIVIDAD (deslizante, last_seen_at + session_idle_minutes);
  -- se expone como MeOut.session.idle_expires_at (RC-16). absolute_expires_at = tope duro (12 h).
  expires_at          timestamptz not null,
  absolute_expires_at timestamptz not null,
  revoked_at          timestamptz,
  ip                  inet,
  user_agent          text,
  -- la empresa activa solo puede ser una de la que el usuario es miembro
  foreign key (active_company_id, user_id)
    references user_company_memberships (company_id, user_id) on delete restrict,
  check (expires_at <= absolute_expires_at)
);
create unique index ux_sessions_token on sessions (token_hash);
create index ix_sessions_user on sessions (user_id);
create index ix_sessions_expires on sessions (absolute_expires_at);

create table password_reset_tokens (
  id         uuid primary key default uuid_v7(),
  token_hash bytea not null check (octet_length(token_hash) = 32),
  user_id    uuid not null references users (id) on delete cascade,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  used_at    timestamptz
);
create unique index ux_pwreset_token on password_reset_tokens (token_hash);
create index ix_pwreset_user on password_reset_tokens (user_id);

create table fiscal_years (
  id         uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  code       text not null,
  start_date date not null,
  end_date   date not null,
  status     text not null default 'open' check (status in ('open', 'closed')),
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, code),
  check (end_date > start_date),
  -- 409 OVERLAPPING_FISCAL_YEAR garantizado por la BD
  exclude using gist (company_id with =, daterange(start_date, end_date, '[]') with &&)
);

create table document_series (
  id            uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  document_type text not null check (document_type in (
    'sales_quote', 'sales_order', 'sales_delivery', 'sales_invoice', 'sales_credit_note',
    'purchase_order', 'purchase_receipt', 'supplier_invoice', 'inventory_adjustment',
    'payment_in', 'payment_out')),
  code          text not null,
  prefix        text not null check (prefix ~ '^[A-Z0-9]{1,10}$'),
  padding       smallint not null default 4 check (padding between 3 and 8),
  is_default    boolean not null default false,
  is_active     boolean not null default true,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, document_type, code)
);
create unique index ux_document_series_default on document_series (company_id, document_type) where is_default;

-- Fila bloqueada con SELECT ... FOR UPDATE para numerar sin saltos (ADR-010, R-13)
create table document_sequences (
  company_id         uuid not null,
  series_id          uuid not null,
  fiscal_year_id     uuid not null,
  next_number        bigint not null default 1 check (next_number >= 1),
  last_document_date date,       -- ultima fecha numerada: base de DATE_BEFORE_LAST_INVOICE
  updated_at         timestamptz not null default now(),
  primary key (series_id, fiscal_year_id),
  foreign key (company_id, series_id) references document_series (company_id, id) on delete restrict,
  foreign key (company_id, fiscal_year_id) references fiscal_years (company_id, id) on delete restrict
);
create index ix_document_sequences_fy on document_sequences (company_id, fiscal_year_id);

-- Auditoria append-only (ADR-009). company_id nullable: login/login_failed sin empresa.
-- Sin FKs compuestas a entidades: el log debe sobrevivir a cualquier cambio.
-- RC-11: retencion de 12 meses en BD. Tabla particionada por rango MENSUAL de occurred_at
-- (limites en UTC); lo anterior se exporta y se elimina la particion (docs/06 §10.1).
-- La PK de una tabla particionada debe incluir la clave de particion: (id, occurred_at).
-- Nadie referencia audit_log por FK, asi que no hay FKs entrantes que lo impidan.
create table audit_log (
  id                 uuid not null default uuid_v7(),
  company_id         uuid references companies (id) on delete restrict,
  user_id            uuid references users (id) on delete restrict,
  occurred_at        timestamptz not null default now(),
  entity_type        text not null,
  entity_id          uuid,
  parent_entity_type text,
  parent_entity_id   uuid,
  action             text not null check (action ~ '^[a-z_]+$'),
  changes            jsonb,
  request_id         text,
  ip                 inet,
  primary key (id, occurred_at),
  check ((parent_entity_type is null) = (parent_entity_id is null))
) partition by range (occurred_at);
-- Los indices de la tabla padre se crean automaticamente en cada particion.
create index ix_audit_company_time on audit_log (company_id, occurred_at desc);
create index ix_audit_entity on audit_log (company_id, entity_type, entity_id, occurred_at desc);
create index ix_audit_parent on audit_log (company_id, parent_entity_id, occurred_at desc) where parent_entity_id is not null;
create index ix_audit_user on audit_log (company_id, user_id, occurred_at desc);

-- Inmutabilidad de una particion (R-09). Los triggers de FILA del padre se clonan solos a cada
-- particion, pero los de SENTENCIA (TRUNCATE) no: un TRUNCATE directo de una particion no pasaria
-- por el trigger del padre. Ademas, los privilegios por defecto dan a erp_app todo sobre tablas
-- nuevas: se le quitan UPDATE/DELETE/TRUNCATE en cada particion.
create or replace function fn_audit_harden_partition(p_partition regclass) returns void
language plpgsql as $$
begin
  execute format('create trigger trg_audit_part_no_truncate before truncate on %s
                  for each statement execute function fn_forbid_mutation()', p_partition);
  execute format('revoke update, delete, truncate on %s from erp_app', p_partition);
end $$;

-- Crea la particion del mes de p_month (limites en UTC). Idempotente. Solo erp_owner.
create or replace function fn_audit_create_partition(p_month date) returns text
language plpgsql as $$
declare
  v_name text := 'audit_log_' || to_char(p_month, 'YYYY_MM');
  v_from text := to_char(date_trunc('month', p_month::timestamp), 'YYYY-MM-DD') || ' 00:00:00+00';
  v_to   text := to_char(date_trunc('month', p_month::timestamp) + interval '1 month', 'YYYY-MM-DD') || ' 00:00:00+00';
begin
  if to_regclass(quote_ident(v_name)) is not null then
    return v_name || ' (ya existia)';
  end if;
  execute format('create table %I partition of audit_log for values from (%L) to (%L)', v_name, v_from, v_to);
  perform fn_audit_harden_partition(quote_ident(v_name)::regclass);
  return v_name;
end $$;

-- Garantiza particion para el mes actual y los p_ahead siguientes. Lo ejecuta el job mensual.
create or replace function fn_audit_ensure_partitions(p_ahead int default 3) returns setof text
language sql as $$
  select fn_audit_create_partition(m::date)
    from generate_series(date_trunc('month', now() at time zone 'UTC'),
                         date_trunc('month', now() at time zone 'UTC') + make_interval(months => p_ahead),
                         interval '1 month') m
$$;

-- Separa (DETACH) las particiones mensuales mas antiguas que p_keep_months meses completos.
-- NO borra nada: la particion queda como tabla suelta para exportarla y luego DROP manual.
-- Con p_keep_months = 12 en dic-2026 separa hasta 2025_11 inclusive. Minimo 12 (RC-11).
create or replace function fn_audit_detach_old_partitions(p_keep_months int default 12) returns setof text
language plpgsql as $$
declare
  r record;
  v_limit date := (date_trunc('month', now() at time zone 'UTC') - make_interval(months => p_keep_months))::date;
begin
  if p_keep_months < 12 then
    raise exception 'La retencion minima de auditoria en BD es de 12 meses' using errcode = 'ERP10';
  end if;
  for r in
    select c.relname
      from pg_inherits i join pg_class c on c.oid = i.inhrelid
     where i.inhparent = 'audit_log'::regclass
       and c.relname ~ '^audit_log_[0-9]{4}_[0-9]{2}$'
       and (to_date(substr(c.relname, 11), 'YYYY_MM') + interval '1 month')::date <= v_limit
     order by c.relname
  loop
    execute format('alter table audit_log detach partition %I', r.relname);
    return next r.relname;
  end loop;
end $$;

-- Solo el propietario (erp_owner) gestiona particiones; erp_app no puede ni ejecutarlas.
revoke execute on function fn_audit_harden_partition(regclass), fn_audit_create_partition(date),
  fn_audit_ensure_partitions(int), fn_audit_detach_old_partitions(int) from public;

-- Particion de seguridad: recoge filas fuera de rango para que auditar nunca falle por falta de
-- particion. Debe estar siempre vacia (checks.sql 6.2); si no lo esta, falta crear una particion.
create table audit_log_default partition of audit_log default;
select fn_audit_harden_partition('audit_log_default');
-- Particiones iniciales: desde oct-2026 (la semilla audita en oct/nov-2026) hasta 3 meses despues
-- del mes actual. Las siguientes las crea el job mensual (docs/06 §10.1).
select fn_audit_create_partition(m::date)
  from generate_series(timestamp '2026-10-01',
                       greatest(timestamp '2026-10-01', date_trunc('month', now() at time zone 'UTC') + interval '3 months'),
                       interval '1 month') m;

-- Eventos de dominio para la futura contabilidad (ADR-013)
create table domain_events (
  id                uuid primary key default uuid_v7(),
  company_id        uuid not null references companies (id) on delete restrict,
  event_type        text not null,
  aggregate_type    text not null,
  aggregate_id      uuid not null,
  occurred_at       timestamptz not null default now(),
  payload           jsonb not null,
  schema_version    integer not null default 1 check (schema_version >= 1),
  accounting_status text not null default 'pending' check (accounting_status in ('pending', 'posted', 'skipped', 'error')),
  processed_at      timestamptz,
  error_message     text,
  check ((accounting_status in ('posted', 'skipped')) = (processed_at is not null) or accounting_status = 'error')
);
create index ix_domain_events_pending on domain_events (company_id, occurred_at)
  where accounting_status in ('pending', 'error');
create index ix_domain_events_aggregate on domain_events (company_id, aggregate_type, aggregate_id);

create table jobs (
  id           uuid primary key default uuid_v7(),
  company_id   uuid references companies (id) on delete restrict,
  job_type     text not null,
  payload      jsonb not null default '{}'::jsonb,
  status       text not null default 'queued' check (status in ('queued', 'running', 'done', 'failed')),
  attempts     integer not null default 0 check (attempts >= 0),
  max_attempts integer not null default 3 check (max_attempts >= 1),
  run_after    timestamptz not null default now(),
  locked_at    timestamptz,
  locked_by    text,
  last_error   text,
  created_at   timestamptz not null default now(),
  finished_at  timestamptz
);
-- SELECT ... WHERE status='queued' AND run_after <= now() ORDER BY run_after FOR UPDATE SKIP LOCKED
create index ix_jobs_queue on jobs (run_after) where status = 'queued';

-- Maestros, almacenes y ajustes de empresa

create table uom_categories (
  id         uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  name       text not null,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, name)
);

create table uoms (
  id          uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  category_id uuid not null,
  code        text not null,
  name        text not null,
  ratio       numeric(19,6) not null check (ratio > 0),     -- unidades de referencia que contiene
  rounding    numeric(18,6) not null default 0.01 check (rounding > 0),
  is_reference boolean not null default false,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, code),
  foreign key (company_id, category_id) references uom_categories (company_id, id) on delete restrict,
  check (not is_reference or ratio = 1)
);
create unique index ux_uoms_one_reference on uoms (category_id) where is_reference;
create index ix_uoms_category on uoms (company_id, category_id);

create table taxes (
  id                  uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  name                text not null,
  rate                numeric(9,4) not null check (rate between -100 and 100),  -- negativo = retencion
  scope               text not null check (scope in ('sale', 'purchase')),
  ledger_account_code text,                   -- F1 texto; F2 FK a cuenta
  valid_from          date not null default date '2000-01-01',
  valid_to            date,
  is_active           boolean not null default true,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, id, scope),
  unique (company_id, scope, name, valid_from),
  check (valid_to is null or valid_to >= valid_from)
);

create table company_currencies (
  company_id    uuid not null references companies (id) on delete restrict,
  currency_code char(3) not null references currencies (code),
  is_enabled    boolean not null default true,
  primary key (company_id, currency_code)
);

create table exchange_rates (
  id            uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  currency_code char(3) not null references currencies (code),
  rate_date     date not null,
  rate          numeric(19,6) not null check (rate > 0),   -- moneda base por 1 unidad
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, currency_code, rate_date),
  foreign key (company_id, currency_code) references company_currencies (company_id, currency_code) on delete restrict
);

create table payment_terms (
  id         uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  name       text not null,
  is_active  boolean not null default true,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, name)
);

-- Suma de percentage = 100: validada en el servicio (422 PERCENT_SUM_NOT_100)
create table payment_term_lines (
  id              uuid primary key default uuid_v7(),
  company_id      uuid not null,
  payment_term_id uuid not null,
  seq             smallint not null check (seq > 0),
  percentage      numeric(9,4) not null check (percentage > 0 and percentage <= 100),
  days            integer not null default 0 check (days >= 0),
  end_of_month    boolean not null default false,
  unique (company_id, id),
  unique (payment_term_id, seq),
  foreign key (company_id, payment_term_id) references payment_terms (company_id, id) on delete cascade
);

create table payment_methods (
  id         uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  code       text not null,
  name       text not null,
  kind       text not null check (kind in ('cash', 'transfer', 'card', 'promissory_note', 'other')),
  is_active  boolean not null default true,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, code)
);

create table partners (
  id                          uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  code                        text not null,
  name                        text not null check (length(btrim(name)) > 0),
  trade_name                  text,
  tax_id                      text,
  tax_id_norm                 text,                       -- mantenido por trigger
  enforce_tax_id_unique       boolean not null default false,   -- mantenido por trigger (R-14)
  is_customer                 boolean not null default false,
  is_supplier                 boolean not null default false,
  email                       text,
  phone                       text,
  website                     text,
  currency_code               char(3) references currencies (code),
  customer_payment_term_id    uuid,
  customer_payment_method_id  uuid,
  supplier_payment_term_id    uuid,
  supplier_payment_method_id  uuid,
  credit_limit                numeric(19,4) check (credit_limit is null or credit_limit >= 0),
  salesperson_id              uuid references users (id) on delete restrict,
  notes                       text,
  is_active                   boolean not null default true,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, code),
  check (is_customer or is_supplier),
  foreign key (company_id, customer_payment_term_id) references payment_terms (company_id, id) on delete restrict,
  foreign key (company_id, customer_payment_method_id) references payment_methods (company_id, id) on delete restrict,
  foreign key (company_id, supplier_payment_term_id) references payment_terms (company_id, id) on delete restrict,
  foreign key (company_id, supplier_payment_method_id) references payment_methods (company_id, id) on delete restrict
);
-- R-14: con tax_id_uniqueness = 'block' el indice unico parcial lo garantiza la BD
create unique index ux_partners_tax_id_block on partners (company_id, tax_id_norm)
  where enforce_tax_id_unique and tax_id_norm is not null;
create index ix_partners_tax_id on partners (company_id, tax_id_norm) where tax_id_norm is not null;
create index ix_partners_name_trgm on partners using gin (name gin_trgm_ops);
create index ix_partners_code_trgm on partners using gin (code gin_trgm_ops);
create index ix_partners_customers on partners (company_id, name) where is_customer;
create index ix_partners_suppliers on partners (company_id, name) where is_supplier;

create table partner_addresses (
  id           uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  partner_id   uuid not null,
  type         text not null check (type in ('billing', 'delivery')),
  label        text,
  street       text not null,
  street2      text,
  city         text not null,
  postal_code  text,
  province     text,
  country_code char(2) not null check (country_code ~ '^[A-Z]{2}$'),
  is_default   boolean not null default false,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, partner_id, id),
  foreign key (company_id, partner_id) references partners (company_id, id) on delete cascade
);
create index ix_partner_addresses_partner on partner_addresses (company_id, partner_id);
create unique index ux_partner_addresses_default on partner_addresses (partner_id, type) where is_default;

create table partner_contacts (
  id         uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  partner_id uuid not null,
  name       text not null,
  role       text,
  email      text,
  phone      text,
  is_primary boolean not null default false,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  foreign key (company_id, partner_id) references partners (company_id, id) on delete cascade
);
create index ix_partner_contacts_partner on partner_contacts (company_id, partner_id);
create unique index ux_partner_contacts_primary on partner_contacts (partner_id) where is_primary;

create table partner_bank_accounts (
  id         uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  partner_id uuid not null,
  iban       text not null check (iban ~ '^[A-Z]{2}[0-9A-Z]{13,32}$'),
  bic        text,
  holder     text,
  is_default boolean not null default false,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (partner_id, iban),
  foreign key (company_id, partner_id) references partners (company_id, id) on delete cascade
);
create index ix_partner_bank_accounts_partner on partner_bank_accounts (company_id, partner_id);
create unique index ux_partner_bank_default on partner_bank_accounts (partner_id) where is_default;

create table product_categories (
  id        uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  parent_id uuid,
  name      text not null,
  path      text not null,        -- materializado: '/<id>/<id>/' (descendientes con LIKE prefijo)
  depth     smallint not null default 1 check (depth >= 1),
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  foreign key (company_id, parent_id) references product_categories (company_id, id) on delete restrict,
  check (parent_id is null or parent_id <> id)
);
create unique index ux_product_categories_name on product_categories
  (company_id, coalesce(parent_id, '00000000-0000-0000-0000-000000000000'::uuid), lower(name));
create index ix_product_categories_path on product_categories (company_id, path text_pattern_ops);
create index ix_product_categories_parent on product_categories (company_id, parent_id);

create table products (
  id              uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  sku             text not null check (length(btrim(sku)) > 0),
  name            text not null check (length(btrim(name)) > 0),
  description     text,
  type            text not null check (type in ('storable', 'consumable', 'service')),
  category_id     uuid,
  uom_id          uuid not null,
  purchase_uom_id uuid,
  sale_price      numeric(19,6) not null default 0 check (sale_price >= 0),
  standard_cost   numeric(19,6) not null default 0 check (standard_cost >= 0),
  barcode         text,
  image_url       text,
  notes           text,
  is_active       boolean not null default true,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, sku),
  foreign key (company_id, category_id) references product_categories (company_id, id) on delete restrict,
  foreign key (company_id, uom_id) references uoms (company_id, id) on delete restrict,
  foreign key (company_id, purchase_uom_id) references uoms (company_id, id) on delete restrict
);
create unique index ux_products_barcode on products (company_id, barcode) where barcode is not null;
create index ix_products_category on products (company_id, category_id);
create index ix_products_name_trgm on products using gin (name gin_trgm_ops);
create index ix_products_sku_trgm on products using gin (sku gin_trgm_ops);
create index ix_products_active_type on products (company_id, type) where is_active;

-- scope del impuesto garantizado por FK (company_id, tax_id, scope)
create table product_taxes (
  company_id uuid not null,
  product_id uuid not null,
  tax_id     uuid not null,
  scope      text not null check (scope in ('sale', 'purchase')),
  primary key (product_id, tax_id),
  foreign key (company_id, product_id) references products (company_id, id) on delete cascade,
  foreign key (company_id, tax_id, scope) references taxes (company_id, id, scope) on delete restrict
);
create index ix_product_taxes_tax on product_taxes (company_id, tax_id);

-- =============================================================================
-- INVENTORY
-- =============================================================================

create table warehouses (
  id                   uuid primary key default uuid_v7(),
  company_id uuid not null references companies (id) on delete restrict,
  code                 text not null,
  name                 text not null,
  street               text,
  street2              text,
  city                 text,
  postal_code          text,
  province             text,
  country_code         char(2) check (country_code ~ '^[A-Z]{2}$'),
  allow_negative_stock boolean not null default false,
  is_active            boolean not null default true,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  unique (company_id, id),
  unique (company_id, code)
);

-- Ajustes de empresa (1:1). Se crea aqui porque referencia almacen y condicion de pago.
create table company_settings (
  company_id                 uuid primary key references companies (id) on delete restrict,
  default_prices_include_tax boolean not null default false,
  tax_id_uniqueness          text not null default 'warn' check (tax_id_uniqueness in ('warn', 'block')),
  tax_rounding               text not null default 'document' check (tax_rounding in ('document', 'line')),
  session_idle_minutes       integer not null default 30 check (session_idle_minutes between 5 and 480),
  default_warehouse_id       uuid,
  default_payment_term_id    uuid,
  created_at timestamptz not null default now(),
  created_by uuid references users (id) on delete restrict,
  updated_at timestamptz not null default now(),
  updated_by uuid references users (id) on delete restrict,
  version    integer not null default 1 check (version >= 1),
  foreign key (company_id, default_warehouse_id) references warehouses (company_id, id) on delete restrict,
  foreign key (company_id, default_payment_term_id) references payment_terms (company_id, id) on delete restrict
);

-- Numeracion sin saltos (ADR-010)

-- Numeracion sin saltos (ADR-010): bloquea la fila de secuencia y la incrementa en la
-- transaccion del llamante. Si la transaccion falla, el numero no se consume.
create or replace function fn_next_document_number(
  p_company uuid, p_series uuid, p_fiscal_year uuid, p_doc_date date,
  p_enforce_date_order boolean default false
) returns table (o_seq bigint, o_number text)
language plpgsql as $$
declare
  v_prefix text;
  v_pad    smallint;
  v_year   integer;
  v_next   bigint;
  v_last   date;
begin
  select s.prefix, s.padding into v_prefix, v_pad
    from document_series s
   where s.company_id = p_company and s.id = p_series and s.is_active;
  if not found then
    raise exception 'SERIES_NOT_FOUND_OR_INACTIVE' using errcode = 'ERP20';
  end if;

  select extract(year from f.start_date)::integer into v_year
    from fiscal_years f
   where f.company_id = p_company and f.id = p_fiscal_year and f.status = 'open'
     and p_doc_date between f.start_date and f.end_date;
  if not found then
    raise exception 'NO_OPEN_FISCAL_YEAR' using errcode = 'ERP21';
  end if;

  insert into document_sequences (company_id, series_id, fiscal_year_id)
  values (p_company, p_series, p_fiscal_year)
  on conflict (series_id, fiscal_year_id) do nothing;

  select d.next_number, d.last_document_date into v_next, v_last
    from document_sequences d
   where d.series_id = p_series and d.fiscal_year_id = p_fiscal_year
     for update;

  if p_enforce_date_order and v_last is not null and p_doc_date < v_last then
    raise exception 'DATE_BEFORE_LAST_INVOICE' using errcode = 'ERP22';
  end if;

  update document_sequences d
     set next_number = v_next + 1,
         last_document_date = greatest(coalesce(d.last_document_date, p_doc_date), p_doc_date),
         updated_at = now()
   where d.series_id = p_series and d.fiscal_year_id = p_fiscal_year;

  o_seq := v_next;
  o_number := v_prefix || '-' || v_year::text || '-' || lpad(v_next::text, v_pad, '0');
  return next;
end $$;


-- updated_at automatico (solo las tablas de esta migracion)
do $$
declare
  t text;
begin
  foreach t in array array[
    'users', 'companies', 'roles', 'user_company_memberships', 'fiscal_years', 'document_series',
    'uom_categories', 'uoms', 'taxes', 'exchange_rates', 'payment_terms', 'payment_methods',
    'partners', 'partner_addresses', 'partner_contacts', 'partner_bank_accounts',
    'product_categories', 'products', 'warehouses', 'company_settings']
  loop
    execute format('create trigger trg_touch_updated_at before update on %I
                    for each row execute function fn_touch_updated_at()', t);
  end loop;
end $$;

-- R-09: append-only

create trigger trg_audit_log_immutable before update or delete on audit_log
  for each row execute function fn_forbid_mutation();
create trigger trg_audit_log_no_truncate before truncate on audit_log
  for each statement execute function fn_forbid_mutation();
create trigger trg_domain_events_guard before update or delete on domain_events
  for each row execute function fn_domain_events_guard();
create trigger trg_domain_events_no_truncate before truncate on domain_events
  for each statement execute function fn_forbid_mutation();


-- R-14: unicidad de NIF segun el ajuste de empresa

create or replace function fn_partner_tax_flag() returns trigger
language plpgsql as $$
begin
  new.tax_id_norm := nullif(upper(regexp_replace(coalesce(new.tax_id, ''), '[^A-Za-z0-9]', '', 'g')), '');
  new.enforce_tax_id_unique := coalesce(
    (select s.tax_id_uniqueness = 'block' from company_settings s where s.company_id = new.company_id), false);
  return new;
end $$;
create trigger trg_partners_tax_flag before insert or update on partners
  for each row execute function fn_partner_tax_flag();

-- Al pasar a 'block' se reevaluan los terceros: si hay NIF duplicados el UPDATE falla por el indice unico
create or replace function fn_settings_tax_mode() returns trigger
language plpgsql as $$
begin
  update partners set tax_id = tax_id where company_id = new.company_id;
  return new;
end $$;
create trigger trg_company_settings_tax_mode after update of tax_id_uniqueness on company_settings
  for each row when (old.tax_id_uniqueness is distinct from new.tax_id_uniqueness)
  execute function fn_settings_tax_mode();


-- Permisos del rol de aplicacion (minimo privilegio, R-09)
grant usage on schema public to erp_app;
grant select, insert, update, delete on all tables in schema public to erp_app;
grant usage, select on all sequences in schema public to erp_app;
revoke update, delete, truncate on audit_log from erp_app;

do $$
declare r record;
begin
  for r in select i.inhrelid::regclass as part from pg_inherits i where i.inhparent = 'audit_log'::regclass
  loop
    execute format('revoke update, delete, truncate on %s from erp_app', r.part);
  end loop;
end $$;

-- domain_events: solo columnas de procesamiento
revoke update, delete, truncate on domain_events from erp_app;
grant update (accounting_status, processed_at, error_message) on domain_events to erp_app;
-- nunca TRUNCATE ni DDL para la aplicacion
revoke truncate on all tables in schema public from erp_app;

alter default privileges in schema public grant select, insert, update, delete on tables to erp_app;
alter default privileges in schema public grant usage, select on sequences to erp_app;
