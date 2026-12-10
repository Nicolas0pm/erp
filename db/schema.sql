-- =============================================================================
-- ERP PyME - esquema PostgreSQL 17 - MVP (fase 1)
-- Fuente: docs/02-arquitectura.md (R-01..R-14), docs/04-decisiones.md
-- Documentacion: docs/06-modelo-datos.md
--
-- Pensado para una BD VACIA (initdb de Docker o BD nueva de Neon). No es
-- idempotente tabla a tabla: en entornos reales el esquema evoluciona con
-- Alembic; este fichero es la "foto" de la revision inicial.
-- Se ejecuta con el rol propietario (NO con el rol de la aplicacion erp_app).
-- =============================================================================
\set ON_ERROR_STOP on

begin;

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

-- -----------------------------------------------------------------------------
-- Funciones base
-- -----------------------------------------------------------------------------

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

-- =============================================================================
-- CORE
-- =============================================================================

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

-- =============================================================================
-- MASTERDATA
-- =============================================================================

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

-- =============================================================================
-- SALES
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

-- =============================================================================
-- PURCHASING
-- =============================================================================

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

-- =============================================================================
-- TREASURY (minimo, ADR-019)
-- =============================================================================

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
  foreign key (company_id, sales_invoice_id, partner_id)
    references sales_invoices (company_id, id, partner_id) on delete restrict,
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

-- =============================================================================
-- FUNCIONES DE NEGOCIO (implementacion de referencia; el backend las replica o las invoca)
-- =============================================================================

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

-- =============================================================================
-- TRIGGERS
-- =============================================================================

-- updated_at en todas las tablas editables
do $$
declare
  t text;
begin
  foreach t in array array[
    'users', 'companies', 'roles', 'user_company_memberships', 'fiscal_years', 'document_series',
    'uom_categories', 'uoms', 'taxes', 'exchange_rates', 'payment_terms', 'payment_methods',
    'partners', 'partner_addresses', 'partner_contacts', 'partner_bank_accounts',
    'product_categories', 'products', 'warehouses', 'company_settings',
    'inventory_adjustments', 'inventory_adjustment_lines',
    'sales_quotes', 'sales_quote_lines', 'sales_orders', 'sales_order_lines',
    'sales_deliveries', 'sales_delivery_lines', 'sales_invoices', 'sales_invoice_lines',
    'stock_reservations',
    'purchase_orders', 'purchase_order_lines', 'purchase_receipts', 'purchase_receipt_lines',
    'supplier_invoices', 'supplier_invoice_lines', 'payments']
  loop
    execute format('create trigger trg_touch_updated_at before update on %I
                    for each row execute function fn_touch_updated_at()', t);
  end loop;
end $$;

-- R-09: append-only
create trigger trg_stock_moves_immutable before update or delete on stock_moves
  for each row execute function fn_forbid_mutation();
create trigger trg_stock_moves_no_truncate before truncate on stock_moves
  for each statement execute function fn_forbid_mutation();
create trigger trg_audit_log_immutable before update or delete on audit_log
  for each row execute function fn_forbid_mutation();
create trigger trg_audit_log_no_truncate before truncate on audit_log
  for each statement execute function fn_forbid_mutation();
create trigger trg_domain_events_guard before update or delete on domain_events
  for each row execute function fn_domain_events_guard();
create trigger trg_domain_events_no_truncate before truncate on domain_events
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

-- R-09: facturas confirmadas
create trigger trg_sales_invoices_guard before update or delete on sales_invoices
  for each row execute function fn_invoice_header_guard('strict');
create trigger trg_supplier_invoices_guard before update or delete on supplier_invoices
  for each row execute function fn_invoice_header_guard('allow_cancel');

create trigger trg_sales_invoice_lines_guard before insert or update or delete on sales_invoice_lines
  for each row execute function fn_child_guard('sales_invoices', 'invoice_id', 'none');
create trigger trg_sales_invoice_line_taxes_guard before insert or update or delete on sales_invoice_line_taxes
  for each row execute function fn_child_guard('sales_invoices', 'invoice_id', 'none');
create trigger trg_sales_invoice_taxes_guard before insert or update or delete on sales_invoice_taxes
  for each row execute function fn_child_guard('sales_invoices', 'invoice_id', 'none');
create trigger trg_sales_invoice_installments_guard before insert or update or delete on sales_invoice_installments
  for each row execute function fn_child_guard('sales_invoices', 'invoice_id', 'residual');

create trigger trg_supplier_invoice_lines_guard before insert or update or delete on supplier_invoice_lines
  for each row execute function fn_child_guard('supplier_invoices', 'invoice_id', 'none');
create trigger trg_supplier_invoice_line_taxes_guard before insert or update or delete on supplier_invoice_line_taxes
  for each row execute function fn_child_guard('supplier_invoices', 'invoice_id', 'none');
create trigger trg_supplier_invoice_taxes_guard before insert or update or delete on supplier_invoice_taxes
  for each row execute function fn_child_guard('supplier_invoices', 'invoice_id', 'none');
create trigger trg_supplier_invoice_installments_guard before insert or update or delete on supplier_invoice_installments
  for each row execute function fn_child_guard('supplier_invoices', 'invoice_id', 'residual');

-- lineas de albaranes y recepciones validados
create trigger trg_sales_delivery_lines_guard before insert or update or delete on sales_delivery_lines
  for each row execute function fn_child_guard('sales_deliveries', 'delivery_id', 'none');
create trigger trg_purchase_receipt_lines_guard before insert or update or delete on purchase_receipt_lines
  for each row execute function fn_child_guard('purchase_receipts', 'receipt_id', 'none');

-- R-08: los documentos numerados no se borran
do $$
declare
  t text;
begin
  foreach t in array array[
    'sales_quotes', 'sales_orders', 'sales_deliveries', 'sales_invoices',
    'purchase_orders', 'purchase_receipts', 'supplier_invoices',
    'inventory_adjustments', 'payments']
  loop
    execute format('create trigger trg_no_delete_numbered before delete on %I
                    for each row execute function fn_no_delete_numbered()', t);
  end loop;
end $$;

-- R-14: bandera de unicidad de NIF segun el ajuste de empresa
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

-- =============================================================================
-- VISTAS DE INTEGRIDAD (RF-INV-004; GET /inventory/integrity-check)
-- Deben devolver 0 filas.
-- =============================================================================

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

create or replace view v_reservation_integrity as
select l.company_id, l.product_id, l.warehouse_id, l.qty_reserved as level_reserved,
       coalesce(r.qty, 0) as reservations_qty
  from stock_levels l
  left join (select company_id, product_id, warehouse_id, sum(quantity) as qty
               from stock_reservations where status = 'active'
              group by company_id, product_id, warehouse_id) r
    on r.company_id = l.company_id and r.product_id = l.product_id and r.warehouse_id = l.warehouse_id
 where l.qty_reserved <> coalesce(r.qty, 0);

-- =============================================================================
-- PERMISOS DEL ROL DE APLICACION (minimo privilegio, R-09)
-- =============================================================================

grant usage on schema public to erp_app;
grant select, insert, update, delete on all tables in schema public to erp_app;
grant usage, select on all sequences in schema public to erp_app;

-- append-only: solo SELECT/INSERT
revoke update, delete, truncate on stock_moves, audit_log from erp_app;
-- el grant masivo de arriba tambien alcanza a las particiones de audit_log: revocar en todas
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

commit;
