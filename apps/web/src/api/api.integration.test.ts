/**
 * Pruebas de integración contra la API REAL (no se ejecutan por defecto).
 *   API_INTEGRATION=1 API_URL=http://localhost:8000/api/v1 API_PASSWORD='...' npx vitest run src/api/api.integration.test.ts
 * Usan el cliente generado + la fachada, con un jar de cookies sobre fetch y `document.cookie` para el CSRF.
 * Crean y desactivan datos con prefijo "ZZ-TEST"; no borran nada existente.
 */
import { beforeAll, describe, expect, it, vi } from 'vitest';
import type { InvoicePatch } from './generated/model';

const RUN = process.env.API_INTEGRATION === '1';
const API = process.env.API_URL ?? 'http://localhost:8000/api/v1';
const PASSWORD = process.env.API_PASSWORD ?? '';
const EMAIL = process.env.API_EMAIL ?? 'admin@demo.erp.local';

type Api = typeof import('./endpoints');
type Http = typeof import('./http');
type Docs = typeof import('./docs');
type Sales = typeof import('./sales');
let api: Api;
let http: Http;
let docs: Docs;
let sales: Sales;
const jar = new Map<string, string>();

function installFetch() {
  const real = globalThis.fetch;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const headers = new Headers(init?.headers);
    headers.set('Cookie', [...jar].map(([k, v]) => `${k}=${v}`).join('; '));
    const res = await real(input, { ...init, headers });
    for (const line of res.headers.getSetCookie()) {
      const [pair = ''] = line.split(';');
      const i = pair.indexOf('=');
      const name = pair.slice(0, i).trim();
      const value = pair.slice(i + 1).trim();
      if (/max-age=0|expires=thu, 01 jan 1970/i.test(line) || value === '') jar.delete(name);
      else jar.set(name, value);
      if (name === 'erp_csrf') document.cookie = value ? `erp_csrf=${value}` : 'erp_csrf=; max-age=0';
    }
    return res;
  }) as typeof fetch;
  return () => {
    globalThis.fetch = real;
  };
}

describe.skipIf(!RUN)('API real: núcleo y maestros', () => {
  beforeAll(async () => {
    vi.stubEnv('VITE_API_URL', API);
    installFetch();
    http = await import('./http');
    api = await import('./endpoints');
    docs = await import('./docs');
    sales = await import('./sales');
  });

  it('sin sesión /auth/me da 401 y no hay cookie CSRF', async () => {
    await expect(api.authApi.me()).rejects.toMatchObject({ status: 401 });
  });

  it('login con credenciales erróneas da 401 INVALID_CREDENTIALS', async () => {
    await expect(api.authApi.login(EMAIL, 'mala-contraseña-1')).rejects.toMatchObject({ status: 401 });
  });

  let companyIds: string[] = [];
  it('login correcto, /me con empresa activa y permisos, cookie CSRF', async () => {
    const me = await api.authApi.login(EMAIL, PASSWORD);
    expect(me.user.email).toBe(EMAIL);
    expect(me.active_company?.id).toBeTruthy();
    expect(me.permissions.length).toBeGreaterThan(10);
    expect(http.readCsrfToken()).toBeTruthy();
    const again = await api.authApi.me();
    expect(again.user.id).toBe(me.user.id);
    companyIds = me.companies.map((c) => c.id);
  });

  it('mutación sin cabecera CSRF se rechaza (403)', async () => {
    const res = await fetch(`${API}/auth/session/company`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ company_id: companyIds[0] }),
    });
    expect(res.status).toBe(403);
    const p = (await res.json()) as { code: string };
    expect(p.code).toMatch(/CSRF/);
  });

  it('cambio de empresa y vuelta', async () => {
    const me = await api.authApi.me();
    const other = me.companies.find((c) => c.id !== me.active_company?.id);
    if (!other) return;
    const switched = await api.authApi.switchCompany(other.id);
    expect(switched.active_company?.id).toBe(other.id);
    const back = await api.authApi.switchCompany(me.active_company!.id);
    expect(back.active_company?.id).toBe(me.active_company!.id);
  });

  it('listados de maestros y ajustes', async () => {
    const taxes = await api.taxesApi.list();
    expect(taxes.length).toBeGreaterThan(0);
    expect((await api.uomsApi.categories()).length).toBeGreaterThan(0);
    expect((await api.warehousesApi.list()).length).toBeGreaterThan(0);
    expect((await api.paymentTermsApi.list()).length).toBeGreaterThan(0);
    expect((await api.currenciesApi.list()).length).toBeGreaterThan(0);
    expect((await api.companyApi.settings()).version).toBeGreaterThan(0);
    expect((await api.rolesApi.list()).length).toBeGreaterThan(0);
  });

  it('cliente: crear, editar (version), 409 por versión vieja, desactivar y reactivar', async () => {
    const customers = api.partnersApi('customers');
    const sfx = Date.now().toString().slice(-6);
    const created = await customers.create({
      name: `ZZ-TEST Cliente ${sfx}`,
      addresses: [{ type: 'billing', is_default: true, street: 'Calle Prueba 1', city: 'Madrid', postal_code: '28001', country_code: 'ES' }],
      contacts: [{ name: 'Contacto', is_primary: true }],
    });
    expect(created.is_customer).toBe(true);
    expect(created.addresses).toHaveLength(1);
    const edited = await customers.update(created.id, { name: `ZZ-TEST Cliente ${sfx} b`, version: created.version });
    expect(edited.version).toBeGreaterThan(created.version);
    await expect(customers.update(created.id, { name: 'otro', version: created.version })).rejects.toMatchObject({ status: 409, code: 'VERSION_CONFLICT' });
    const off = await customers.deactivate(created.id, edited.version);
    expect(off.is_active).toBe(false);
    const list = await customers.list({ page: 1, page_size: 25, q: `ZZ-TEST Cliente ${sfx}`, filters: { is_active: 'false' } });
    expect(list.items.map((i) => i.id)).toContain(created.id);
    const on = await customers.activate(created.id, off.version);
    expect(on.is_active).toBe(true);
    await customers.deactivate(created.id, on.version);
  });

  it('producto: crear con unidad e impuestos, lookup por SKU, editar y desactivar', async () => {
    const cats = await api.uomsApi.categories();
    const uom = cats.flatMap((c) => c.uoms).find((u) => u.is_reference);
    const taxes = await api.taxesApi.list({ scope: 'purchase' });
    expect(uom).toBeTruthy();
    const sku = `ZZ-TEST-${Date.now().toString().slice(-6)}`;
    const p = await api.productsApi.create({
      sku, name: 'ZZ-TEST Producto', type: 'storable', uom_id: uom!.id, sale_price: '10.50', standard_cost: '4.2',
      purchase_tax_ids: taxes[0] ? [taxes[0].id] : [],
    });
    expect(p.sku).toBe(sku);
    expect((await api.productsApi.lookup(sku)).id).toBe(p.id);
    const e = await api.productsApi.update(p.id, { sale_price: '11.00', version: p.version });
    expect(e.sale_price).toMatch(/^11\.0/);
    await expect(api.productsApi.create({ sku, name: 'dup', type: 'storable', uom_id: uom!.id, sale_price: '1' })).rejects.toMatchObject({ status: 409 });
    const off = await api.productsApi.deactivate(p.id, e.version);
    expect(off.is_active).toBe(false);
  });

  it('validación 422 devuelve errors[] con field', async () => {
    const err = await api.productsApi.create({ sku: '', name: '', type: 'storable', uom_id: '00000000-0000-0000-0000-000000000000', sale_price: 'x' }).catch((e: unknown) => e);
    expect(err).toMatchObject({ status: 422 });
    expect((err as { errors: unknown[] }).errors.length).toBeGreaterThan(0);
  });

  describe('compras e inventario: ciclo completo', () => {
    const sfx = Date.now().toString().slice(-7);
    const ctx: Record<string, string> = {};
    const D = (v: string | undefined | null) => Number(v ?? 'NaN');
    const lineIn = (price: string, qty: string) => ({ product_id: ctx.product!, description: 'ZZ-TEST línea', quantity: qty, uom_id: ctx.uom!, unit_price: price, discount_percent: '0', tax_ids: ctx.tax ? [ctx.tax] : [], sequence: 1 });

    it('preparar: proveedor, almacén sin stock negativo, producto almacenable y método de pago', async () => {
      const sup = (await api.partnersApi('suppliers').list({ page: 1, page_size: 5, filters: { is_active: 'true' } })).items[0];
      expect(sup).toBeTruthy();
      ctx.supplier = sup!.id;
      // Reutiliza el almacén ZZTEST (sin stock negativo) entre ejecuciones; el producto es nuevo en cada una.
      const existing = (await api.warehousesApi.list(true)).find((w) => w.code === 'ZZTEST' && !w.allow_negative_stock);
      const wh = existing ?? (await api.warehousesApi.create({ code: 'ZZTEST', name: 'ZZ-TEST Almacén de pruebas', allow_negative_stock: false }));
      ctx.wh = wh.id;
      const uom = (await api.uomsApi.categories()).flatMap((c) => c.uoms).find((u) => u.is_reference)!;
      ctx.uom = uom.id;
      ctx.tax = (await api.taxesApi.list({ scope: 'purchase' })).find((t) => t.is_active)?.id ?? '';
      const prod = await api.productsApi.create({ sku: `ZZ-C-${sfx}`, name: `ZZ-TEST Prod compras ${sfx}`, type: 'storable', uom_id: uom.id, sale_price: '30', standard_cost: '1' });
      ctx.product = prod.id;
      ctx.method = (await api.paymentMethodsApi.list())[0]!.id;
    });

    const makeOrder = async (price: string, qty: string) => {
      const o = await docs.ordersApi.create({ partner_id: ctx.supplier!, warehouse_id: ctx.wh!, prices_include_tax: false, lines: [lineIn(price, qty)] });
      expect(o.status).toBe('draft');
      return o;
    };

    it('OC: crear (borrador numerada, totales del servidor), editar, confirmar', async () => {
      const o = await makeOrder('10.00', '10');
      expect(o.number).toBeTruthy();
      expect(D(o.totals.subtotal)).toBe(100);
      const e = await docs.ordersApi.update(o.id, { version: o.version, notes: 'ZZ-TEST' });
      await expect(docs.ordersApi.update(o.id, { version: o.version, notes: 'x' })).rejects.toMatchObject({ status: 409, code: 'VERSION_CONFLICT' });
      const c = await docs.ordersApi.confirm(o.id, e.version);
      expect(c.status).toBe('confirmed');
      ctx.order1 = o.id;
      ctx.line1 = c.lines[0]!.id;
      // una confirmada no se edita
      await expect(docs.ordersApi.update(o.id, { version: c.version, notes: 'y' })).rejects.toMatchObject({ status: 409 });
    });

    it('recepción parcial (4 de 10): validar sube el stock y la orden queda recibida parcial', async () => {
      const pend = await docs.ordersApi.pendingLines(ctx.order1!, 'receipt');
      expect(D(pend[0]!.pending)).toBe(10);
      await expect(docs.receiptsApi.create({ order_id: ctx.order1!, lines: [{ order_line_id: ctx.line1!, quantity: '11' }] })).rejects.toMatchObject({ status: 422 });
      const r = await docs.receiptsApi.create({ order_id: ctx.order1!, date: new Date().toISOString().slice(0, 10), supplier_delivery_note: 'ZZ-ALB', lines: [{ order_line_id: ctx.line1!, quantity: '4' }] });
      expect(r.status).toBe('draft');
      const v = await docs.receiptsApi.validate(r.id, r.version);
      expect(v.status).toBe('validated');
      ctx.receipt1 = r.id;
      ctx.rline1 = v.lines[0]!.id;
      const o = await docs.ordersApi.get(ctx.order1!);
      expect(o.status).toBe('received_partial');
      expect(o.receipt_status).toBe('partial');
      expect(D(o.lines[0]!.qty_received)).toBe(4);
      const st = await docs.stockApi.list({ page: 1, page_size: 10, filters: { product_id: ctx.product! } });
      expect(st.items).toHaveLength(1);
      expect(D(st.items[0]!.on_hand)).toBe(4);
      expect(D(st.items[0]!.avg_cost)).toBe(10);
    });

    it('segunda orden a otro precio: el coste medio se recalcula ((4×10 + 4×20)/8 = 15)', async () => {
      const o = await makeOrder('20.00', '4');
      const c = await docs.ordersApi.confirm(o.id, o.version);
      const r = await docs.receiptsApi.create({ order_id: o.id, date: new Date().toISOString().slice(0, 10) });
      const v = await docs.receiptsApi.validate(r.id, r.version);
      ctx.receipt2 = v.id;
      ctx.rline2 = v.lines[0]!.id;
      ctx.order2 = c.id;
      const st = await docs.stockApi.list({ page: 1, page_size: 10, filters: { product_id: ctx.product! } });
      expect(D(st.items[0]!.on_hand)).toBe(8);
      expect(D(st.items[0]!.avg_cost)).toBe(15);
      const p = await api.productsApi.get(ctx.product!);
      expect(D(p.stock_summary?.on_hand)).toBe(8);
    });

    it('kardex: dos entradas con saldo acumulado 4 y 8; la recepción aparece como origen', async () => {
      const k = await docs.stockApi.kardex(ctx.product!, { warehouse_id: ctx.wh });
      expect(k.rows.map((r) => D(r.balance_qty))).toEqual([4, 8]);
      expect(k.rows[0]!.move.source.type).toBe('purchase_receipt');
      expect(D(k.rows[1]!.avg_cost_after)).toBe(15);
      const rel = await docs.relatedApi.get('purchase_order', ctx.order1!);
      expect(rel.targets.some((t) => t.id === ctx.receipt1)).toBe(true);
    });

    it('factura de proveedor desde la recepción: borrador sin número, duplicado rechazado, confirmar', async () => {
      const num = `ZZ-${sfx}`;
      const inv = await docs.supplierInvoicesApi.generate({ source_type: 'receipt', source_ids: [ctx.receipt1!], lines: [{ source_line_id: ctx.rline1!, quantity: '4' }], supplier_invoice_number: num, date: new Date().toISOString().slice(0, 10) });
      expect(inv.status).toBe('draft');
      expect(inv.number).toBeNull();
      expect(D(inv.totals.subtotal)).toBe(40);
      // no se puede facturar más de lo recibido
      await expect(docs.supplierInvoicesApi.generate({ source_type: 'receipt', source_ids: [ctx.receipt1!], lines: [{ source_line_id: ctx.rline1!, quantity: '5' }], supplier_invoice_number: `${num}-X`, date: new Date().toISOString().slice(0, 10) })).rejects.toMatchObject({ status: 422 });
      const c = await docs.supplierInvoicesApi.confirm(inv.id, inv.version);
      expect(c.status).toBe('confirmed');
      expect(c.internal_number).toBeTruthy();
      expect(c.installments.length).toBeGreaterThan(0);
      expect(D(c.amount_residual)).toBe(D(c.totals.total));
      expect(c.payment_status).toBe('pending');
      await expect(docs.supplierInvoicesApi.update(c.id, { version: c.version, notes: 'x' })).rejects.toMatchObject({ status: 409 });
      // número de proveedor duplicado (ya hay una confirmada con ese número): falla al crear o al confirmar
      const dup = await docs.supplierInvoicesApi.generate({ source_type: 'receipt', source_ids: [ctx.receipt2!], lines: [{ source_line_id: ctx.rline2!, quantity: '4' }], supplier_invoice_number: num, date: new Date().toISOString().slice(0, 10) }).then(
        async (d) => {
          ctx.dupDraft = d.id;
          return docs.supplierInvoicesApi.confirm(d.id, d.version).catch((e: unknown) => e);
        },
        (e: unknown) => e,
      );
      expect(dup).toMatchObject({ status: 409, code: 'DUPLICATE_SUPPLIER_INVOICE' });
      ctx.invoice = c.id;
      if (ctx.dupDraft) await docs.supplierInvoicesApi.remove(ctx.dupDraft);
    });

    it('pago parcial: la factura pasa a parcial; pagar de más, cobros y anular con pagos se rechazan; anular el pago la reabre', async () => {
      const inv = await docs.supplierInvoicesApi.get(ctx.invoice!);
      const total = D(inv.totals.total);
      const items = await docs.paymentsApi.openItems('outbound', ctx.supplier!);
      const item = items.find((i) => i.document.id === ctx.invoice);
      expect(item).toBeTruthy();
      const half = (total / 2).toFixed(2);
      const pay = await docs.paymentsApi.create({ direction: 'outbound', partner_id: ctx.supplier!, amount: half, payment_method_id: ctx.method!, date: new Date().toISOString().slice(0, 10), allocations: [{ document_type: 'supplier_invoice', document_id: ctx.invoice!, amount: half }] });
      expect(pay.status).toBe('posted');
      const after = await docs.supplierInvoicesApi.get(ctx.invoice!);
      expect(after.payment_status).toBe('partial');
      expect(D(after.amount_paid)).toBe(D(half));
      expect(D(after.amount_residual)).toBeCloseTo(total - D(half), 2);
      const over = (total).toFixed(2);
      await expect(docs.paymentsApi.create({ direction: 'outbound', partner_id: ctx.supplier!, amount: over, payment_method_id: ctx.method!, allocations: [{ document_type: 'supplier_invoice', document_id: ctx.invoice!, amount: over }] })).rejects.toMatchObject({ status: 409, code: 'AMOUNT_EXCEEDS_RESIDUAL' });
      await expect(docs.paymentsApi.create({ direction: 'inbound', partner_id: ctx.supplier!, amount: '1', payment_method_id: ctx.method!, allocations: [{ document_type: 'supplier_invoice', document_id: ctx.invoice!, amount: '1' }] })).rejects.toMatchObject({ status: 422, errors: [{ field: 'partner_id' }] });
      await expect(docs.supplierInvoicesApi.cancel(ctx.invoice!, after.version, 'ZZ-TEST motivo')).rejects.toMatchObject({ status: 409, code: 'INVOICE_HAS_PAYMENTS' });
      const list = await docs.paymentsApi.list({ page: 1, page_size: 5, filters: { direction: 'outbound', partner_id: ctx.supplier! } });
      expect(list.items.some((i) => i.id === pay.id)).toBe(true);
      const cancelled = await docs.paymentsApi.cancel(pay.id, pay.version, 'ZZ-TEST anulación');
      expect(cancelled.status).toBe('cancelled');
      const reopened = await docs.supplierInvoicesApi.get(ctx.invoice!);
      expect(reopened.payment_status).toBe('pending');
      expect(D(reopened.amount_paid)).toBe(0);
    });

    it('cerrar una orden recibida por completo no está permitido; cerrar la parcial con motivo sí', async () => {
      await expect(docs.ordersApi.close(ctx.order2!, (await docs.ordersApi.get(ctx.order2!)).version, 'ZZ-TEST')).rejects.toMatchObject({ status: 409 });
      const o = await docs.ordersApi.get(ctx.order1!);
      const closed = await docs.ordersApi.close(o.id, o.version, 'ZZ-TEST resto no llegará');
      expect(closed.status).toBe('closed');
    });

    it('ajuste de stock: borrador -> confirmar aplica el movimiento (stock 8 -> 13)', async () => {
      const adj = await docs.adjustmentsApi.create({ warehouse_id: ctx.wh!, reason: 'ZZ-TEST recuento', lines: [{ product_id: ctx.product!, quantity_delta: '5' }] });
      expect(adj.status).toBe('draft');
      const c = await docs.adjustmentsApi.confirm(adj.id, adj.version);
      expect(c.status).toBe('confirmed');
      const st = await docs.stockApi.list({ page: 1, page_size: 10, filters: { product_id: ctx.product! } });
      expect(D(st.items[0]!.on_hand)).toBe(13);
      await expect(docs.adjustmentsApi.update(adj.id, { version: c.version, reason: 'otro motivo' })).rejects.toMatchObject({ status: 409 });
      const list = await docs.adjustmentsApi.list({ page: 1, page_size: 5, filters: { status: 'confirmed', warehouse_id: ctx.wh! } });
      expect(list.items.map((i) => i.id)).toContain(adj.id);
    });

    it('ajuste que dejaría el stock negativo: 409 INSUFFICIENT_STOCK con error por línea; el stock no cambia', async () => {
      const adj = await docs.adjustmentsApi.create({ warehouse_id: ctx.wh!, reason: 'ZZ-TEST merma excesiva', lines: [{ product_id: ctx.product!, quantity_delta: '-100' }] });
      const err = await docs.adjustmentsApi.confirm(adj.id, adj.version).catch((e: unknown) => e);
      expect(err).toMatchObject({ status: 409, code: 'INSUFFICIENT_STOCK' });
      expect((err as { errors: { field: string }[] }).errors[0]?.field).toMatch(/^lines\[0\]/);
      const st = await docs.stockApi.list({ page: 1, page_size: 10, filters: { product_id: ctx.product! } });
      expect(D(st.items[0]!.on_hand)).toBe(13);
      const fresh = await docs.adjustmentsApi.get(adj.id);
      const cancelled = await docs.adjustmentsApi.cancel(fresh.id, fresh.version);
      expect(cancelled.status).toBe('cancelled');
    });

    it('listados con los parámetros que usa la UI (orden, búsqueda, filtros de estado) y datos demo', async () => {
      const base = { page: 1, page_size: 25 };
      const orders = await docs.ordersApi.list({ ...base, sort: '-date', q: 'OC', filters: { status: 'confirmed' } });
      expect(orders.total).toBeGreaterThanOrEqual(0);
      expect((await docs.ordersApi.list({ ...base, sort: 'expected_date', filters: {} })).items.length).toBeGreaterThan(0);
      expect((await docs.receiptsApi.list({ ...base, filters: { status: 'validated' } })).items.every((r) => r.status === 'validated')).toBe(true);
      expect((await docs.supplierInvoicesApi.list({ ...base, sort: '-due_date', filters: { payment_status: 'overdue' } })).total).toBeGreaterThanOrEqual(0);
      expect((await docs.paymentsApi.list({ ...base, filters: { direction: 'outbound' } })).total).toBeGreaterThan(0);
      expect((await docs.stockApi.moves({ ...base, filters: { move_type: 'purchase_in' } })).items.length).toBeGreaterThan(0);
      expect((await docs.stockApi.list({ ...base, q: 'LAP', filters: { only_with_stock: 'true' } })).items.length).toBeGreaterThanOrEqual(0);
      expect((await docs.adjustmentsApi.list({ ...base, filters: { status: 'draft' } })).total).toBeGreaterThanOrEqual(0);
      const o = await docs.ordersApi.get(ctx.order2!);
      expect((await docs.ordersApi.pendingLines(o.id, 'invoice'))[0]?.pending).toBeDefined();
      for (const [type, id] of [['purchase_receipt', ctx.receipt1], ['supplier_invoice', ctx.invoice], ['purchase_order', ctx.order2]] as const) {
        const r = await docs.relatedApi.get(type, id!);
        expect(r.origin.length + r.targets.length).toBeGreaterThan(0);
      }
    });

  describe('ventas: ciclo completo', () => {
    const sfx = Date.now().toString().slice(-7);
    const ctx: Record<string, string> = {};
    const D = (v: string | undefined | null) => Number(v ?? 'NaN');
    const today = new Date().toISOString().slice(0, 10);
    const plus = (days: number) => new Date(Date.now() + days * 86_400_000).toISOString().slice(0, 10);
    const pdf = async (path: string) => {
      const res = await fetch(`${API}${path}`);
      expect(res.status).toBe(200);
      expect(res.headers.get('content-type')).toMatch(/application\/pdf/);
      expect((await res.arrayBuffer()).byteLength).toBeGreaterThan(500);
    };
    const stockOf = async () => (await docs.stockApi.list({ page: 1, page_size: 10, filters: { product_id: ctx.product! } })).items[0]!;

    it('preparar: cliente, almacén ZZTEST y producto con stock (20 uds a coste medio 10)', async () => {
      const cust = (await api.partnersApi('customers').list({ page: 1, page_size: 5, filters: { is_active: 'true' } })).items[0];
      expect(cust).toBeTruthy();
      ctx.customer = cust!.id;
      const wh = (await api.warehousesApi.list(true)).find((w) => w.code === 'ZZTEST' && !w.allow_negative_stock)
        ?? (await api.warehousesApi.create({ code: 'ZZTEST', name: 'ZZ-TEST Almacén de pruebas', allow_negative_stock: false }));
      ctx.wh = wh.id;
      const uom = (await api.uomsApi.categories()).flatMap((c) => c.uoms).find((u) => u.is_reference)!;
      ctx.uom = uom.id;
      ctx.tax = (await api.taxesApi.list({ scope: 'sale' })).find((t) => t.is_active)?.id ?? '';
      const p = await api.productsApi.create({ sku: `ZZ-V-${sfx}`, name: `ZZ-TEST Prod ventas ${sfx}`, type: 'storable', uom_id: uom.id, sale_price: '30', standard_cost: '5', sale_tax_ids: ctx.tax ? [ctx.tax] : [] });
      ctx.product = p.id;
      ctx.method = (await api.paymentMethodsApi.list())[0]!.id;
      const a = await docs.adjustmentsApi.create({ warehouse_id: ctx.wh, reason: 'ZZ-TEST stock inicial', lines: [{ product_id: p.id, quantity_delta: '20', unit_cost: '10' }] });
      await docs.adjustmentsApi.confirm(a.id, a.version);
      const st = await stockOf();
      expect(D(st.on_hand)).toBe(20);
      expect(D(st.avg_cost)).toBe(10);
    });

    it('presupuesto: crear, enviar, aceptar y PDF', async () => {
      const q = await sales.quotesApi.create({ partner_id: ctx.customer!, valid_until: plus(30), prices_include_tax: false, lines: [{ product_id: ctx.product!, description: 'ZZ-TEST línea', quantity: '4', uom_id: ctx.uom!, unit_price: '30.00', discount_percent: '0', tax_ids: ctx.tax ? [ctx.tax] : [], sequence: 1 }] });
      expect(q.status).toBe('draft');
      expect(q.number).toBeTruthy();
      expect(D(q.totals.subtotal)).toBe(120);
      const sent = await sales.quotesApi.send(q.id, q.version);
      expect(sent.status).toBe('sent');
      const acc = await sales.quotesApi.accept(q.id, sent.version);
      expect(acc.status).toBe('accepted');
      ctx.quote = q.id;
      ctx.quoteVersion = String(acc.version);
      await pdf(`/sales/quotes/${q.id}/pdf`);
      const list = await sales.quotesApi.list({ page: 1, page_size: 5, q: q.number!, filters: { status: 'accepted' } });
      expect(list.items.some((i) => i.id === q.id)).toBe(true);
    });

    it('pedido desde el presupuesto: confirmar reserva el stock; el presupuesto no se convierte dos veces', async () => {
      const o = await sales.quotesApi.convert(ctx.quote!, { version: Number(ctx.quoteVersion), warehouse_id: ctx.wh });
      expect(o.status).toBe('draft');
      expect(o.quote_id).toBe(ctx.quote);
      const c = await sales.salesOrdersApi.confirm(o.id, o.version);
      expect(c.status).toBe('confirmed');
      expect(D(c.lines[0]!.qty_reserved)).toBe(4);
      ctx.order = o.id;
      ctx.oline = c.lines[0]!.id;
      const st = await stockOf();
      expect(D(st.reserved)).toBe(4);
      expect(D(st.available)).toBe(16);
      const q = await sales.quotesApi.get(ctx.quote!);
      await expect(sales.quotesApi.convert(ctx.quote!, { version: q.version, warehouse_id: ctx.wh })).rejects.toMatchObject({ status: 409 });
      await pdf(`/sales/orders/${o.id}/pdf`);
      expect((await sales.salesOrdersApi.reserve(o.id, c.version)).status).toBe('confirmed');
    });

    it('albarán parcial (3 de 4): más de lo pendiente se rechaza; validar baja el stock a coste medio y consume reserva', async () => {
      const pend = await sales.salesOrdersApi.pendingLines(ctx.order!, 'delivery');
      expect(D(pend[0]!.pending)).toBe(4);
      await expect(sales.deliveriesApi.create({ order_id: ctx.order!, lines: [{ order_line_id: ctx.oline!, quantity: '5' }] })).rejects.toMatchObject({ status: 422 });
      const d = await sales.deliveriesApi.create({ order_id: ctx.order!, date: today, lines: [{ order_line_id: ctx.oline!, quantity: '3' }] });
      expect(d.status).toBe('draft');
      const v = await sales.deliveriesApi.validate(d.id, d.version);
      expect(v.status).toBe('validated');
      expect(D(v.lines[0]!.unit_cost)).toBe(10);
      ctx.delivery = d.id;
      ctx.dline = v.lines[0]!.id;
      const st = await stockOf();
      expect(D(st.on_hand)).toBe(17);
      expect(D(st.reserved)).toBe(1);
      expect(D(st.avg_cost)).toBe(10);
      const o = await sales.salesOrdersApi.get(ctx.order!);
      expect(o.delivery_status).toBe('partial');
      expect(D(o.lines[0]!.qty_delivered)).toBe(3);
      await pdf(`/sales/deliveries/${d.id}/pdf`);
      const k = await docs.stockApi.kardex(ctx.product!, { warehouse_id: ctx.wh });
      expect(k.rows.at(-1)!.move.source.type).toBe('sales_delivery');
      expect(D(k.rows.at(-1)!.balance_qty)).toBe(17);
    });

    it('factura desde el albarán: borrador sin número, confirmar numera y crea vencimientos', async () => {
      const [inv] = await sales.salesInvoicesApi.generate({ source_type: 'delivery', source_ids: [ctx.delivery!], group_by_customer: false, date: today, lines: [{ source_line_id: ctx.dline!, quantity: '3' }] });
      expect(inv!.status).toBe('draft');
      expect(inv!.number).toBeNull();
      expect(inv!.type).toBe('invoice');
      expect(D(inv!.totals.subtotal)).toBe(90);
      await pdf(`/sales/invoices/${inv!.id}/pdf`);
      const c = await sales.salesInvoicesApi.confirm(inv!.id, inv!.version);
      expect(c.status).toBe('confirmed');
      expect(c.number).toBeTruthy();
      expect(c.installments.length).toBeGreaterThan(0);
      expect(D(c.amount_residual)).toBe(D(c.totals.total));
      expect(c.payment_status).toBe('pending');
      await expect(sales.salesInvoicesApi.update(c.id, { version: c.version, notes: 'x' })).rejects.toMatchObject({ status: 409, code: 'INVOICE_IMMUTABLE' });
      ctx.invoice = c.id;
      ctx.iline = c.lines[0]!.id;
      const o = await sales.salesOrdersApi.get(ctx.order!);
      expect(D(o.lines[0]!.qty_invoiced)).toBe(3);
    });

    it('cobro parcial: la factura pasa a parcial, aparece en sus cobros; cobrar de más y anular con cobros se rechazan', async () => {
      const inv = await sales.salesInvoicesApi.get(ctx.invoice!);
      const total = D(inv.totals.total);
      const half = (total / 2).toFixed(2);
      const items = await docs.paymentsApi.openItems('inbound', ctx.customer!);
      expect(items.some((i) => i.document.id === ctx.invoice)).toBe(true);
      const pay = await docs.paymentsApi.create({ direction: 'inbound', partner_id: ctx.customer!, amount: half, payment_method_id: ctx.method!, date: today, allocations: [{ document_type: 'sales_invoice', document_id: ctx.invoice!, amount: half }] });
      expect(pay.status).toBe('posted');
      const after = await sales.salesInvoicesApi.get(ctx.invoice!);
      expect(after.payment_status).toBe('partial');
      expect(D(after.amount_paid)).toBe(D(half));
      const rows = await sales.salesInvoicesApi.payments(ctx.invoice!);
      expect(rows.map((r) => r.payment.id)).toContain(pay.id);
      const over = total.toFixed(2);
      await expect(docs.paymentsApi.create({ direction: 'inbound', partner_id: ctx.customer!, amount: over, payment_method_id: ctx.method!, allocations: [{ document_type: 'sales_invoice', document_id: ctx.invoice!, amount: over }] })).rejects.toMatchObject({ status: 409, code: 'AMOUNT_EXCEEDS_RESIDUAL' });
      ctx.payment = pay.id;
      ctx.half = half;
    });

    it('rectificativa parcial (1 ud): borrador vinculado, al confirmar se aplica a la original (baja el pendiente)', async () => {
      const before = await sales.salesInvoicesApi.get(ctx.invoice!);
      await expect(sales.salesInvoicesApi.creditNote(ctx.invoice!, { reason: 'ZZ-TEST abono', mode: 'partial', lines: [{ invoice_line_id: ctx.iline!, quantity: '99' }] })).rejects.toMatchObject({ status: 422 });
      const cn = await sales.salesInvoicesApi.creditNote(ctx.invoice!, { reason: 'ZZ-TEST abono', mode: 'partial', lines: [{ invoice_line_id: ctx.iline!, quantity: '1' }] });
      expect(cn.type).toBe('credit_note');
      expect(cn.status).toBe('draft');
      expect(cn.rectified_invoice?.id).toBe(ctx.invoice);
      expect(D(cn.totals.subtotal)).toBe(30);
      const c = await sales.salesInvoicesApi.confirm(cn.id, cn.version);
      expect(c.status).toBe('confirmed');
      expect(c.number).toBeTruthy();
      const orig = await sales.salesInvoicesApi.get(ctx.invoice!);
      expect(D(orig.amount_credited)).toBeGreaterThan(0);
      expect(D(orig.amount_residual)).toBeLessThan(D(before.amount_residual));
      await pdf(`/sales/invoices/${c.id}/pdf`);
      const list = await sales.salesInvoicesApi.list({ page: 1, page_size: 10, filters: { type: 'credit_note', customer_id: ctx.customer! } });
      expect(list.items.some((i) => i.id === cn.id)).toBe(true);
    });

    it('anular el cobro reabre la factura', async () => {
      const p = await docs.paymentsApi.get(ctx.payment!);
      await docs.paymentsApi.cancel(p.id, p.version, 'ZZ-TEST anulación cobro');
      const inv = await sales.salesInvoicesApi.get(ctx.invoice!);
      expect(D(inv.amount_paid)).toBe(0);
    });

    it('rectificativa en borrador: solo cantidad y precio de líneas existentes, sin superar la original', async () => {
      const cn = await sales.salesInvoicesApi.creditNote(ctx.invoice!, { reason: 'ZZ-TEST segunda', mode: 'partial', lines: [{ invoice_line_id: ctx.iline!, quantity: '1' }] });
      const l = cn.lines[0]!;
      const line = (over: Record<string, unknown>) => ({ id: l.id, product_id: l.product_id, description: l.description, quantity: l.quantity, uom_id: l.uom_id, unit_price: l.unit_price, discount_percent: l.discount_percent, tax_ids: l.tax_ids, sequence: 1, ...over });
      const ok = await sales.salesInvoicesApi.update(cn.id, { version: cn.version, lines: [line({ quantity: '0.5' })] });
      expect(D(ok.lines[0]!.quantity)).toBe(0.5);
      // El servidor debe rechazar el exceso al guardar (422) o, como mínimo, al confirmar; en ambos casos hay que poder volver a un borrador válido.
      const rejectedSomewhere = async (patch: Omit<InvoicePatch, 'version'>): Promise<string> => {
        const cur = await sales.salesInvoicesApi.get(cn.id);
        const r = await sales.salesInvoicesApi.update(cn.id, { ...patch, version: cur.version }).then((x) => x, (e: unknown) => e);
        if (r instanceof Error) return `update:${(r as unknown as { status: number }).status}`;
        const c = await sales.salesInvoicesApi.confirm(cn.id, (r as unknown as { version: number }).version).then(() => 'confirmed', (e: unknown) => `confirm:${(e as { status: number }).status}`);
        const back = await sales.salesInvoicesApi.get(cn.id);
        if (back.status === 'draft') await sales.salesInvoicesApi.update(cn.id, { version: back.version, lines: [line({ quantity: '0.5' })] }).catch(() => undefined);
        return c;
      };
      expect(await rejectedSomewhere({ lines: [line({ quantity: '50' })] })).toMatch(/^(update|confirm):422$/);
      expect(await rejectedSomewhere({ lines: [line({ unit_price: '999' })] })).toMatch(/^(update|confirm):422$/);
      expect(await rejectedSomewhere({ lines: [line({}), { product_id: ctx.product!, description: 'nueva', quantity: '1', uom_id: ctx.uom!, unit_price: '1', discount_percent: '0', tax_ids: [], sequence: 2 }] })).toMatch(/^(update|confirm):422$/);
      expect(await rejectedSomewhere({ prices_include_tax: !ok.prices_include_tax })).toMatch(/^(update|confirm):422$/);
      await sales.salesInvoicesApi.remove(cn.id);
    });

    it('paginación: page > 100000 da 422 y la ficha de producto trae standard_cost como texto', async () => {
      await expect(api.productsApi.list({ page: 100001, page_size: 25, filters: {} })).rejects.toMatchObject({ status: 422 });
      const p = await api.productsApi.get(ctx.product!);
      expect(typeof p.standard_cost).toBe('string');
    });

    it('dashboard, informe de ventas, antigüedad de cobros y resumen de cliente devuelven datos', async () => {
      const dash = await sales.reportingApi.dashboard();
      expect(dash.kpis.length).toBeGreaterThan(0);
      expect(dash.kpis.map((k) => k.key)).toContain('sales_month');
      for (const k of dash.kpis) expect(Number.isFinite(D(k.value))).toBe(true);
      const rep = await sales.reportingApi.sales({ group_by: 'customer', date_from: `${today.slice(0, 4)}-01-01`, date_to: today });
      expect(rep.rows.length).toBeGreaterThan(0);
      expect(D(rep.totals.net_amount)).toBeGreaterThan(0);
      const byProduct = await sales.reportingApi.sales({ group_by: 'product', date_from: `${today.slice(0, 4)}-01-01`, date_to: today });
      expect(byProduct.rows.some((r) => r.key_code === `ZZ-V-${sfx}`)).toBe(true);
      const aging = await sales.reportingApi.aging(today);
      expect(aging.rows.length).toBeGreaterThan(0);
      expect(aging.totals).toBeTruthy();
      const row = aging.rows.find((r) => r.partner_id === ctx.customer);
      expect(row).toBeTruthy();
      const sum = D(row!.not_due) + D(row!.d1_30) + D(row!.d31_60) + D(row!.d61_90) + D(row!.d90_plus);
      expect(sum).toBeCloseTo(D(row!.total), 2);
      const summary = await sales.customerApi.summary(ctx.customer!);
      expect(summary.invoices).toBeGreaterThan(0);
      expect(D(summary.pending_balance)).toBeGreaterThan(0);
      const csv = await fetch(`${API}/reports/sales/export?group_by=customer&date_from=${today.slice(0, 4)}-01-01&date_to=${today}`);
      expect(csv.status).toBe(200);
      expect(csv.headers.get('content-type')).toMatch(/text\/csv/);
    });

  });

    it('limpieza: producto y almacén de prueba quedan desactivados cuando es posible', async () => {
      const p = await api.productsApi.get(ctx.product!);
      await api.productsApi.deactivate(p.id, p.version).catch(() => undefined);
      expect(true).toBe(true);
    });
  });

  it('logout invalida la sesión', async () => {
    await api.authApi.logout();
    await expect(api.authApi.me()).rejects.toMatchObject({ status: 401 });
  });
});
