-- =============================================================================
-- Comprobaciones del esquema y la semilla. Ejecutar DESPUES de schema.sql + seed.sql:
--   psql -h localhost -U erp_owner -d erp -f db/checks.sql
-- Cada prueba negativa imprime "OK: ..." si la BD rechaza la operacion y aborta
-- el script con "FAIL: ..." si la acepta. No deja datos modificados.
-- =============================================================================
\set ON_ERROR_STOP on
\pset pager off

\echo '--- 1. Stock por almacen (saldo materializado) y coste medio por producto'
select w.code as almacen, p.sku, l.qty_on_hand, l.qty_reserved, (l.qty_on_hand - l.qty_reserved) as disponible, c.avg_cost
  from stock_levels l
  join warehouses w on w.company_id = l.company_id and w.id = l.warehouse_id
  join products p on p.company_id = l.company_id and p.id = l.product_id
  join product_costs c on c.company_id = l.company_id and c.product_id = l.product_id
 where l.company_id = (select id from companies where tax_id = 'B00000001')
 order by w.code, p.sku;

\echo '--- 2. Integridad: las tres vistas deben devolver 0 filas'
select (select count(*) from v_stock_integrity) as stock_vs_movimientos,
       (select count(*) from v_cost_integrity) as coste_vs_movimientos,
       (select count(*) from v_reservation_integrity) as reservas;

\echo '--- 3. Kardex del portatil (LAP-001) en el almacen central, con saldo acumulado'
select m.move_date, m.move_type, m.quantity, m.unit_cost, m.avg_cost_after,
       sum(m.quantity * m.direction) over (partition by m.product_id, m.warehouse_id order by m.move_date, m.seq) as saldo
  from stock_moves m
  join products p on p.company_id = m.company_id and p.id = m.product_id and p.sku = 'LAP-001'
  join warehouses w on w.company_id = m.company_id and w.id = m.warehouse_id and w.code = 'CEN'
 order by m.move_date, m.seq;
-- Esperado: +12 @520 | -5 @520 | +10 @535 con avg_cost_after = 528.823529 y saldo 17

\echo '--- 4. Numeracion sin saltos: por serie y ejercicio, count(*) = max(number_seq)'
select s.document_type, count(*) as documentos, max(d.number_seq) as ultimo
  from (select series_id, number_seq from sales_invoices where number is not null
        union all select series_id, number_seq from payments
        union all select series_id, number_seq from purchase_orders) d
  join document_series s on s.id = d.series_id
 group by s.document_type, d.series_id
having count(*) <> max(d.number_seq);
-- Esperado: 0 filas

\echo '--- 5. Aging de cobros a 2026-12-08 (vencimientos con pendiente)'
select p.code, p.name,
       sum(i.amount_residual) filter (where date '2026-12-08' - i.due_date <= 0)               as no_vencido,
       sum(i.amount_residual) filter (where date '2026-12-08' - i.due_date between 1 and 30)    as d1_30,
       sum(i.amount_residual) filter (where date '2026-12-08' - i.due_date between 31 and 60)   as d31_60,
       sum(i.amount_residual) filter (where date '2026-12-08' - i.due_date > 60)                as d60_mas,
       sum(i.amount_residual)                                                                   as total
  from sales_invoice_installments i
  join sales_invoices f on f.company_id = i.company_id and f.id = i.invoice_id and f.status = 'confirmed'
  join partners p on p.company_id = f.company_id and p.id = f.partner_id
 where i.company_id = (select id from companies where tax_id = 'B00000001') and i.amount_residual > 0
 group by p.code, p.name
 order by p.code;
-- Esperado: C-00001 2399.02 (d31_60) y C-00002 580.80 (d1_30)

\echo '--- 6. Pruebas negativas'
do $$
declare
  v_c1 uuid := (select id from companies where tax_id = 'B00000001');
  v_c2 uuid := (select id from companies where tax_id = 'A00000002');
  v_before bigint;
  v_after  bigint;
  v_part   text;
begin
  -- 6.1 movimientos de stock inmutables
  begin
    update stock_moves set quantity = quantity + 1;
    raise exception 'FAIL: UPDATE sobre stock_moves aceptado';
  exception when sqlstate 'ERP10' then raise notice 'OK: UPDATE de stock_moves rechazado'; end;
  begin
    delete from stock_moves;
    raise exception 'FAIL: DELETE sobre stock_moves aceptado';
  exception when sqlstate 'ERP10' then raise notice 'OK: DELETE de stock_moves rechazado'; end;
  begin
    truncate stock_moves;
    raise exception 'FAIL: TRUNCATE sobre stock_moves aceptado';
  exception when sqlstate 'ERP10' then raise notice 'OK: TRUNCATE de stock_moves rechazado'; end;

  -- 6.2 auditoria append-only y eventos con columnas protegidas
  begin
    update audit_log set action = 'x';
    raise exception 'FAIL: UPDATE sobre audit_log aceptado';
  exception when sqlstate 'ERP10' then raise notice 'OK: UPDATE de audit_log rechazado'; end;
  -- 6.2b audit_log particionada (RC-11): la inmutabilidad vale en el padre y en cada particion
  begin
    delete from audit_log;
    raise exception 'FAIL: DELETE sobre audit_log aceptado';
  exception when sqlstate 'ERP10' then raise notice 'OK: DELETE de audit_log rechazado'; end;
  begin
    update audit_log_2026_10 set action = 'x';
    raise exception 'FAIL: UPDATE directo sobre una particion de audit_log aceptado';
  exception when sqlstate 'ERP10' then raise notice 'OK: UPDATE directo sobre una particion rechazado'; end;
  begin
    delete from audit_log_2026_10;
    raise exception 'FAIL: DELETE directo sobre una particion de audit_log aceptado';
  exception when sqlstate 'ERP10' then raise notice 'OK: DELETE directo sobre una particion rechazado'; end;
  begin
    truncate audit_log;
    raise exception 'FAIL: TRUNCATE sobre audit_log aceptado';
  exception when sqlstate 'ERP10' then raise notice 'OK: TRUNCATE de audit_log rechazado'; end;
  begin
    truncate audit_log_2026_10;
    raise exception 'FAIL: TRUNCATE directo de una particion aceptado';
  exception when sqlstate 'ERP10' then raise notice 'OK: TRUNCATE directo de una particion rechazado'; end;
  -- existe particion para hoy: una fila con fecha actual NO cae en la particion por defecto
  begin
    insert into audit_log (entity_type, action) values ('check', 'check') returning tableoid::regclass::text into v_part;
    if v_part <> 'audit_log_' || to_char(now() at time zone 'UTC', 'YYYY_MM') then
      raise exception 'FAIL: la fila de hoy fue a % (falta la particion del mes actual)', v_part;
    end if;
    raise notice 'OK: existe particion para la fecha actual (%)', v_part;
    raise exception 'ROLLBACK_SIMULADO';
  exception when raise_exception then
    if sqlerrm <> 'ROLLBACK_SIMULADO' then raise; end if;
  end;
  if to_regclass('audit_log_' || to_char((now() at time zone 'UTC') + interval '1 month', 'YYYY_MM')) is null then
    raise exception 'FAIL: falta la particion del mes siguiente (ejecutar fn_audit_ensure_partitions)';
  end if;
  raise notice 'OK: existe la particion del mes siguiente';
  if (select count(*) from audit_log_default) <> 0 then
    raise exception 'FAIL: audit_log_default contiene filas (falta crear una particion)';
  end if;
  raise notice 'OK: la particion por defecto de audit_log esta vacia';
  if (select count(*) from audit_log) <> 6 then
    raise exception 'FAIL: la semilla debia dejar 6 filas en audit_log';
  end if;
  raise notice 'OK: las 6 filas de auditoria de la semilla estan en sus particiones';
  begin
    perform fn_audit_detach_old_partitions(6);
    raise exception 'FAIL: se acepto una retencion inferior a 12 meses';
  exception when sqlstate 'ERP10' then raise notice 'OK: retencion minima de 12 meses garantizada'; end;
  begin
    update domain_events set payload = '{}'::jsonb;
    raise exception 'FAIL: UPDATE de payload en domain_events aceptado';
  exception when sqlstate 'ERP10' then raise notice 'OK: payload de domain_events inmutable'; end;
  begin
    update domain_events set accounting_status = 'skipped', processed_at = now()
     where id = (select id from domain_events where accounting_status = 'pending' limit 1);
    raise notice 'OK: columnas de procesamiento de domain_events actualizables';
    raise exception 'ROLLBACK_SIMULADO';
  exception when raise_exception then
    if sqlerrm <> 'ROLLBACK_SIMULADO' then raise; end if;
  end;

  -- 6.3 FKs compuestas: no se puede cruzar de empresa
  begin
    insert into products (company_id, sku, name, type, uom_id)
    values (v_c2, 'CRUZ-1', 'Producto con unidad de otra empresa', 'storable',
            (select id from uoms where company_id = v_c1 and code = 'UD'));
    raise exception 'FAIL: FK cruzada entre empresas aceptada';
  exception when foreign_key_violation then raise notice 'OK: FK cruzada entre empresas rechazada (products.uom_id)'; end;
  begin
    insert into stock_levels (company_id, product_id, warehouse_id)
    values (v_c2, (select id from products where company_id = v_c1 and sku = 'LAP-001'),
                  (select id from warehouses where company_id = v_c2 and code = 'PRIN'));
    raise exception 'FAIL: stock_levels cruzado aceptado';
  exception when foreign_key_violation then raise notice 'OK: FK cruzada entre empresas rechazada (stock_levels.product_id)'; end;

  -- 6.4 stock negativo
  begin
    perform fn_record_stock_move(v_c1, (select id from products where company_id = v_c1 and sku = 'LAP-001'),
              (select id from warehouses where company_id = v_c1 and code = 'CEN'), 'sale_out', 1000, null,
              date '2026-12-08', 'sales_delivery', gen_random_uuid(), null, null);
    raise exception 'FAIL: stock negativo aceptado';
  exception when sqlstate 'ERP03' then raise notice 'OK: stock negativo rechazado (INSUFFICIENT_STOCK)'; end;

  -- 6.5 solo productos almacenables tienen movimientos
  begin
    perform fn_record_stock_move(v_c1, (select id from products where company_id = v_c1 and sku = 'SRV-INS'),
              (select id from warehouses where company_id = v_c1 and code = 'CEN'), 'adjustment_in', 1, 1,
              date '2026-12-08', 'inventory_adjustment', gen_random_uuid(), null, null);
    raise exception 'FAIL: movimiento de un servicio aceptado';
  exception when sqlstate 'ERP32' then raise notice 'OK: un servicio no admite movimientos de stock'; end;

  -- 6.6 factura confirmada inmutable (cabecera y lineas), pero el pendiente si se actualiza
  begin
    update sales_invoices set amount_net = amount_net + 1 where number = 'FV-2026-0001';
    raise exception 'FAIL: cabecera de factura confirmada modificada';
  exception when sqlstate 'ERP11' then raise notice 'OK: cabecera de factura confirmada inmutable'; end;
  begin
    update sales_invoice_lines set quantity = quantity + 1
     where invoice_id = (select id from sales_invoices where number = 'FV-2026-0001') and line_no = 1;
    raise exception 'FAIL: linea de factura confirmada modificada';
  exception when sqlstate 'ERP11' then raise notice 'OK: lineas de factura confirmada inmutables'; end;
  begin
    delete from sales_invoices where number = 'FV-2026-0001';
    raise exception 'FAIL: factura confirmada borrada';
  exception when sqlstate 'ERP11' or sqlstate 'ERP12' then raise notice 'OK: factura confirmada no se borra'; end;

  -- 6.7 un documento numerado no se borra
  begin
    delete from sales_orders where number like 'PED-2026-%';
    raise exception 'FAIL: pedido numerado borrado';
  exception when sqlstate 'ERP12' then raise notice 'OK: documentos numerados no se borran'; end;

  -- 6.8 la numeracion no consume numero si la transaccion falla
  select next_number into v_before from document_sequences
   where series_id = (select id from document_series where company_id = v_c1 and document_type = 'sales_invoice');
  begin
    perform * from fn_next_document_number(v_c1,
        (select id from document_series where company_id = v_c1 and document_type = 'sales_invoice'),
        (select id from fiscal_years where company_id = v_c1 and code = '2026'), date '2026-12-08', true);
    raise exception 'ROLLBACK_SIMULADO';
  exception when raise_exception then
    if sqlerrm <> 'ROLLBACK_SIMULADO' then raise; end if;
  end;
  select next_number into v_after from document_sequences
   where series_id = (select id from document_series where company_id = v_c1 and document_type = 'sales_invoice');
  if v_before <> v_after then raise exception 'FAIL: el numero se consumio pese al rollback (% -> %)', v_before, v_after; end if;
  raise notice 'OK: numeracion sin saltos (next_number sigue en %)', v_after;

  -- 6.9 fecha anterior a la ultima factura de la serie
  begin
    perform * from fn_next_document_number(v_c1,
        (select id from document_series where company_id = v_c1 and document_type = 'sales_invoice'),
        (select id from fiscal_years where company_id = v_c1 and code = '2026'), date '2026-01-02', true);
    raise exception 'FAIL: fecha anterior aceptada';
  exception when sqlstate 'ERP22' then raise notice 'OK: DATE_BEFORE_LAST_INVOICE'; end;

  -- 6.10 NIF unico por empresa con tax_id_uniqueness = block (empresa 1); en la 2 (warn) se permite
  begin
    insert into partners (company_id, code, name, tax_id, is_customer) values (v_c1, 'C-99999', 'Duplicado', 'B-123.456-78', true);
    raise exception 'FAIL: NIF duplicado aceptado con block';
  exception when unique_violation then raise notice 'OK: NIF duplicado rechazado con tax_id_uniqueness=block'; end;
  begin
    insert into partners (company_id, code, name, tax_id, is_customer) values (v_c2, 'C-99999', 'Duplicado permitido', 'B99999990', true);
    raise notice 'OK: NIF duplicado permitido con tax_id_uniqueness=warn (el servicio emite el aviso)';
    raise exception 'ROLLBACK_SIMULADO';
  exception when raise_exception then
    if sqlerrm <> 'ROLLBACK_SIMULADO' then raise; end if;
  end;

  -- 6.11 ejercicios solapados
  begin
    insert into fiscal_years (company_id, code, start_date, end_date) values (v_c1, '2026-B', date '2026-06-01', date '2027-05-31');
    raise exception 'FAIL: ejercicio solapado aceptado';
  exception when exclusion_violation then raise notice 'OK: ejercicios solapados rechazados'; end;

  -- 6.12 factura de proveedor: mismo numero del proveedor, dos veces confirmada
  begin
    insert into supplier_invoices (id, company_id, series_id, fiscal_year_id, number_seq, number, supplier_invoice_number,
                                   partner_id, invoice_date, due_date, currency_code, prices_include_tax, status,
                                   partner_snapshot, confirmed_at, amount_net, amount_tax, amount_total, amount_residual)
    select gen_random_uuid(), v_c1, series_id, fiscal_year_id, 9999, 'FP-2026-9999', 'dt-2026-0457 ',
           partner_id, invoice_date, due_date, 'EUR', false, 'confirmed', '{}'::jsonb, now(), 1, 0, 1, 1
      from supplier_invoices where supplier_invoice_number = 'DT-2026-0457';
    raise exception 'FAIL: factura de proveedor duplicada aceptada';
  exception when unique_violation then raise notice 'OK: DUPLICATE_SUPPLIER_INVOICE garantizado por indice unico'; end;

  -- 6.13 reservas y asignaciones: coherencia direccion/tercero
  begin
    insert into payment_allocations (company_id, payment_id, direction, partner_id, sales_invoice_id, amount)
    select v_c1, p.id, 'outbound', p.partner_id, (select id from sales_invoices where number = 'FV-2026-0001'), 1
      from payments p where p.number = 'PG-2026-0001';
    raise exception 'FAIL: asignacion con direccion/tercero incoherente aceptada';
  exception when check_violation or foreign_key_violation then raise notice 'OK: asignacion incoherente rechazada'; end;

  -- 6.14 minimo privilegio del rol de aplicacion
  set local role erp_app;
  begin
    update stock_moves set quantity = 1;
    raise exception 'FAIL: erp_app pudo hacer UPDATE en stock_moves';
  exception when insufficient_privilege then raise notice 'OK: erp_app sin UPDATE en stock_moves'; end;
  begin
    delete from audit_log;
    raise exception 'FAIL: erp_app pudo hacer DELETE en audit_log';
  exception when insufficient_privilege then raise notice 'OK: erp_app sin DELETE en audit_log'; end;
  begin
    execute format('update %I set action = ''x''', 'audit_log_' || to_char(now() at time zone 'UTC', 'YYYY_MM'));
    raise exception 'FAIL: erp_app pudo hacer UPDATE en una particion de audit_log';
  exception when insufficient_privilege then raise notice 'OK: erp_app sin UPDATE en las particiones de audit_log'; end;
  begin
    execute format('truncate %I', 'audit_log_' || to_char(now() at time zone 'UTC', 'YYYY_MM'));
    raise exception 'FAIL: erp_app pudo hacer TRUNCATE en una particion de audit_log';
  exception when insufficient_privilege then raise notice 'OK: erp_app sin TRUNCATE en las particiones de audit_log'; end;
  begin
    insert into audit_log (entity_type, action) values ('check', 'check');
    raise notice 'OK: erp_app puede insertar auditoria';
    raise exception 'ROLLBACK_SIMULADO';
  exception when raise_exception then
    if sqlerrm <> 'ROLLBACK_SIMULADO' then raise; end if;
  end;
  begin
    perform fn_audit_create_partition(date '2030-01-01');
    raise exception 'FAIL: erp_app pudo crear particiones';
  exception when insufficient_privilege then raise notice 'OK: erp_app no puede gestionar particiones de auditoria'; end;
  begin
    execute 'drop table products';
    raise exception 'FAIL: erp_app pudo hacer DROP';
  exception when insufficient_privilege then raise notice 'OK: erp_app sin DROP (no es propietario)'; end;
  reset role;
end $$;

-- 6.15 permisos de la semilla (RC-13) y nombre del rol (RC-39)
do $$
declare
  v_c1 uuid := (select id from companies where tax_id = 'B00000001');
begin
  if (select count(*) from permissions where code = 'core.user.export') <> 1 then
    raise exception 'FAIL: falta el permiso core.user.export';
  end if;
  if not exists (select 1 from role_permissions rp join roles r on r.company_id = rp.company_id and r.id = rp.role_id
                  where rp.company_id = v_c1 and r.name = 'Admin' and rp.permission_code = 'core.user.export')
     or (select count(*) from role_permissions where company_id = v_c1 and permission_code = 'core.user.export') <> 1 then
    raise exception 'FAIL: core.user.export debe tenerlo solo Admin';
  end if;
  raise notice 'OK: core.user.export existe y solo lo tiene Admin';

  if not exists (select 1 from role_permissions rp join roles r on r.company_id = rp.company_id and r.id = rp.role_id
                  where rp.company_id = v_c1 and r.name = 'Ventas' and rp.permission_code = 'inventory.warehouse.view') then
    raise exception 'FAIL: Ventas sin inventory.warehouse.view';
  end if;
  raise notice 'OK: Ventas tiene inventory.warehouse.view';

  if (select count(distinct r.name) from role_permissions rp join roles r on r.company_id = rp.company_id and r.id = rp.role_id
       where rp.company_id = v_c1 and rp.permission_code = 'reporting.dashboard.view') <> 7
     or exists (select 1 from role_permissions rp join roles r on r.company_id = rp.company_id and r.id = rp.role_id
                 where rp.company_id = v_c1 and r.name = 'Empleado' and rp.permission_code = 'reporting.dashboard.view') then
    raise exception 'FAIL: reporting.dashboard.view debe estar en 7 roles (todos salvo Empleado)';
  end if;
  raise notice 'OK: reporting.dashboard.view en 7 roles, no en Empleado';

  if not exists (select 1 from roles where company_id = v_c1 and name = 'Almacén')
     or exists (select 1 from roles where name = 'Almacen') then
    raise exception 'FAIL: el rol debe llamarse Almacén (con tilde)';
  end if;
  raise notice 'OK: rol Almacén con tilde';

  if (select count(*) from role_permissions rp join roles r on r.company_id = rp.company_id and r.id = rp.role_id
       where rp.company_id = v_c1 and (r.name, rp.permission_code) in (
         ('Almacén', 'sales.delivery.create'), ('Almacén', 'purchasing.receipt.create'),
         ('Gerente', 'inventory.adjustment.approve'),
         ('Gerente', 'masterdata.product.view_cost'), ('Compras', 'masterdata.product.view_cost'),
         ('Contabilidad', 'masterdata.product.view_cost'),
         ('Ventas', 'treasury.payment.create_inbound'), ('Compras', 'treasury.payment.create_outbound'))) <> 8
     or exists (select 1 from role_permissions rp join roles r on r.company_id = rp.company_id and r.id = rp.role_id
                 where rp.company_id = v_c1 and r.name = 'Ventas' and rp.permission_code = 'treasury.payment.create_outbound') then
    raise exception 'FAIL: permisos aceptados por el usuario (Almacén, view_cost, cobros/pagos, aprobación de ajustes) alterados';
  end if;
  raise notice 'OK: se mantienen Almacén, view_cost, cobros/pagos y aprobación de ajustes';
end $$;

\echo '--- 7. Resumen'
-- tablas = tablas de negocio; no cuenta las particiones de audit_log (relispartition)
select (select count(*) from pg_class c join pg_namespace n on n.oid = c.relnamespace
         where n.nspname = 'public' and c.relkind in ('r', 'p') and not c.relispartition) as tablas,
       (select count(*) from pg_inherits where inhparent = 'audit_log'::regclass) as particiones_audit,
       (select count(*) from stock_moves) as movimientos,
       (select count(*) from sales_invoices where status = 'confirmed') as facturas_confirmadas;
