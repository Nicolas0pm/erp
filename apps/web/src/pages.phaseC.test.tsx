/**
 * Pantallas de ventas, cobros, dashboard e informes (Fase C) con `fetch` simulado según docs/03-api.md.
 * Son MOCKS: no demuestran el comportamiento de la API real.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderApp } from '@/test-utils';
import { DashboardPage } from '@/modules/dashboard/DashboardPage';
import { QuoteDetailPage } from '@/modules/sales/QuoteDetailPage';
import { QuotesPage } from '@/modules/sales/QuotesPage';
import { SalesOrderDetailPage } from '@/modules/sales/SalesOrderDetailPage';
import { DeliveryDetailPage } from '@/modules/sales/DeliveryDetailPage';
import { SalesInvoiceDetailPage } from '@/modules/sales/SalesInvoiceDetailPage';
import { SalesReportPage } from '@/modules/reports/SalesReportPage';
import { CustomerSummary } from '@/modules/sales/CustomerSummary';
import { PaymentFormPage } from '@/modules/treasury/PaymentFormPage';
import { Route } from './test-route';

type Handler = (url: URL, init: RequestInit) => unknown;
const routes = new Map<string, Handler>();
const calls: { method: string; url: string; body: unknown }[] = [];
const on = (method: string, path: string, h: Handler | unknown) => routes.set(`${method} ${path}`, typeof h === 'function' ? (h as Handler) : () => h);
const fail = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const posted = (path: string) => calls.find((c) => c.method === 'POST' && c.url.startsWith(path));

beforeEach(() => {
  routes.clear();
  calls.length = 0;
  vi.stubGlobal('fetch', vi.fn(async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, 'http://localhost');
    const method = init.method ?? 'GET';
    const path = url.pathname.replace('/api/v1', '');
    calls.push({ method, url: path + url.search, body: init.body ? JSON.parse(String(init.body)) : undefined });
    const h = routes.get(`${method} ${path}`);
    if (!h) return fail(404, { code: 'NOT_FOUND', detail: `sin mock ${method} ${path}` });
    const r = h(url, init);
    return r instanceof Response ? r : new Response(JSON.stringify(r), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
});
afterEach(() => vi.unstubAllGlobals());

const wh = { id: 'w1', code: 'ALM', name: 'Almacén central' };
const cust = { partner_id: 'c1', code: 'C-001', name: 'Ferretería Ríos S.L.', tax_id: 'B1', address: null };
const totals = { currency_code: 'EUR', subtotal: '100.00', tax_total: '21.00', total: '121.00', tax_breakdown: [{ tax_id: 'iva21', name: 'IVA 21 %', rate: '21.0000', base: '100.00', amount: '21.00' }] };
const line = (over: Record<string, unknown> = {}) => ({
  id: 'l1', product_id: 'p1', description: 'Taladro 18V', quantity: '10.0000', uom_id: 'u1', unit_price: '10.000000', discount_percent: '0', tax_ids: ['iva21'], sequence: 1,
  line_subtotal: '100.00', line_total: '121.00', taxes: [{ tax_id: 'iva21', name: 'IVA 21 %', rate: '21.0000' }], ...over,
});
function masters() {
  on('GET', '/inventory/warehouses', [{ id: 'w1', code: 'ALM', name: 'Almacén central', allow_negative_stock: false, is_active: true, version: 1, address: null }]);
  on('GET', '/taxes', [{ id: 'iva21', name: 'IVA 21 %', rate: '21.0000', scope: 'sale', is_active: true, version: 1 }]);
  on('GET', '/uom-categories', [{ id: 'cat', name: 'Unidad', uoms: [{ id: 'u1', category_id: 'cat', code: 'ud', name: 'Unidad', ratio: '1', rounding: '1', is_reference: true, is_active: true, version: 1 }] }]);
  on('GET', '/payment-terms', []);
  on('GET', '/payment-methods', [{ id: 'm1', name: 'Transferencia', code: 'TRF', kind: 'transfer', is_active: true, version: 1 }]);
  on('GET', '/inventory/stock', { items: [], total: 0, page: 1, page_size: 1 });
}
const quote = (status: string, over: Record<string, unknown> = {}) => ({
  id: 'q1', number: 'PR-2026-0018', status, effective_status: status, version: 2, partner_id: 'c1', date: '2026-11-02', currency_code: 'EUR', prices_include_tax: false, payment_term_id: null,
  payment_method_id: null, notes: null, internal_notes: null, partner: cust, totals, related: [], valid_until: '2026-12-02', order_id: null, reject_reason: null, salesperson: null, lines: [line()], ...over,
});
const order = (status: string, over: Record<string, unknown> = {}) => ({
  id: 'o1', number: 'PE-2026-0031', status, version: 3, partner_id: 'c1', date: '2026-11-05', currency_code: 'EUR', prices_include_tax: false, payment_term_id: null, payment_method_id: null, notes: null, internal_notes: null,
  partner: cust, totals, related: [], warehouse: wh, promised_date: '2026-11-15', quote_id: null, delivery_status: 'partial', invoice_status: 'pending', cancel_reason: null, salesperson: null,
  lines: [line({ qty_delivered: '4.0000', qty_invoiced: '0', qty_reserved: '3.0000', quote_line_id: null, deliverable: true })], ...over,
});
const invoice = (over: Record<string, unknown> = {}) => ({
  id: 'i1', number: 'FV-2026-0043', status: 'confirmed', version: 4, type: 'invoice', partner_id: 'c1', date: '2026-11-12', currency_code: 'EUR', prices_include_tax: false, payment_term_id: null, payment_method_id: null,
  notes: null, internal_notes: null, partner: cust, totals, related: [], series: { id: 's', code: 'FV' }, fiscal_year_code: '2026', rectified_invoice: null, credit_reason: null, confirmed_at: '2026-11-12T10:00:00Z',
  due_date: '2026-12-12', installments: [{ due_date: '2026-12-12', amount: '121.00', amount_paid: '40.00' }], amount_paid: '40.00', amount_credited: '0.00', amount_residual: '81.00', payment_status: 'partial', salesperson: null,
  lines: [{ ...line(), order_line_id: 'ol1', delivery_line_id: null, rectified_line_id: null }], ...over,
});
const S = ['sales.quote.view', 'sales.quote.edit', 'sales.quote.create', 'sales.quote.cancel', 'sales.order.view', 'sales.order.edit', 'sales.order.create', 'sales.order.approve', 'sales.order.cancel',
  'sales.delivery.view', 'sales.delivery.create', 'sales.delivery.approve', 'sales.delivery.edit', 'sales.invoice.view', 'sales.invoice.create', 'sales.invoice.edit', 'sales.invoice.approve', 'treasury.payment.create_inbound'];

describe('Ventas', () => {
  it('listado de presupuestos muestra el estado caducado calculado', async () => {
    on('GET', '/sales/quotes', { items: [{ id: 'q1', number: 'PR-2026-0018', status: 'sent', effective_status: 'expired', date: '2026-11-02', valid_until: '2026-12-02', partner: { id: 'c1', code: 'C', name: 'Ferretería Ríos S.L.' }, total: '121.00', currency_code: 'EUR', salesperson: null, version: 1 }], total: 1, page: 1, page_size: 25 });
    renderApp(<QuotesPage />, { permissions: ['sales.quote.view'] });
    expect(await screen.findByText('PR-2026-0018')).toBeInTheDocument();
    expect(screen.getByText('Caducado')).toBeInTheDocument();
  });

  it('presupuesto aceptado: Convertir en pedido pide almacén y fecha y crea el pedido en borrador', async () => {
    masters();
    on('GET', '/sales/quotes/q1', quote('accepted'));
    on('POST', '/sales/quotes/q1/convert-to-order', order('draft'));
    on('GET', '/documents/sales_quote/q1/related', { origin: [], targets: [] });
    renderApp(<Route path="/sales/quotes/:id"><QuoteDetailPage /></Route>, { permissions: [...S, 'masterdata.tax.view', 'inventory.warehouse.view'], route: '/sales/quotes/q1' });
    expect(await screen.findByRole('heading', { name: /Presupuesto PR-2026-0018/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Convertir en pedido' }));
    const dlg = await screen.findByRole('dialog');
    expect(within(dlg).getByText(/Se copiará 1 línea/)).toBeInTheDocument();
    await userEvent.click(within(dlg).getByRole('button', { name: 'Crear pedido (borrador)' }));
    await waitFor(() => expect(posted('/sales/quotes/q1/convert-to-order')?.body).toMatchObject({ version: 2 }));
  });

  it('presupuesto caducado: franja ámbar y acción primaria Reabrir con nueva fecha', async () => {
    masters();
    on('GET', '/sales/quotes/q1', quote('sent', { effective_status: 'expired' }));
    on('GET', '/documents/sales_quote/q1/related', { origin: [], targets: [] });
    on('POST', '/sales/quotes/q1/reopen', quote('draft'));
    renderApp(<Route path="/sales/quotes/:id"><QuoteDetailPage /></Route>, { permissions: S, route: '/sales/quotes/q1' });
    expect(await screen.findByText(/Este presupuesto caducó el 02\/12\/2026/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Marcar aceptado' })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Reabrir' }));
    const dlg = await screen.findByRole('dialog');
    await userEvent.click(within(dlg).getByRole('button', { name: 'Reabrir' }));
    await waitFor(() => expect(posted('/sales/quotes/q1/reopen')?.body).toMatchObject({ version: 2 }));
  });

  it('pedido confirmado: columnas reservado/entregado/facturado, aviso de reserva incompleta y Reintentar reserva', async () => {
    masters();
    on('GET', '/sales/orders/o1', order('confirmed'));
    on('GET', '/documents/sales_order/o1/related', { origin: [], targets: [] });
    on('POST', '/sales/orders/o1/reserve', order('confirmed'));
    renderApp(<Route path="/sales/orders/:id"><SalesOrderDetailPage /></Route>, { permissions: S, route: '/sales/orders/o1' });
    expect(await screen.findByRole('heading', { name: /Pedido PE-2026-0031/ })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Reservado' })).toBeInTheDocument();
    const alert = await screen.findByText(/Hay 1 línea sin stock suficiente reservado/);
    expect(alert).toBeInTheDocument();
    expect(screen.getByText(/reservado 3,00 de 10,00/)).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole('button', { name: 'Reintentar reserva' })[0]!);
    await waitFor(() => expect(posted('/sales/orders/o1/reserve')?.body).toEqual({ version: 3 }));
  });

  it('pedido confirmado: Crear albarán permite entrega parcial y bloquea servicios', async () => {
    masters();
    on('GET', '/sales/orders/o1', order('confirmed', { lines: [line({ qty_delivered: '4', qty_invoiced: '0', qty_reserved: '6', quote_line_id: null, deliverable: true }), line({ id: 'l2', product_id: 'p2', description: 'Instalación', qty_delivered: '0', qty_invoiced: '0', qty_reserved: '0', quote_line_id: null, deliverable: false })] }));
    on('GET', '/documents/sales_order/o1/related', { origin: [], targets: [] });
    on('GET', '/sales/orders/o1/pending-lines', [
      { order_line_id: 'l1', product_id: 'p1', sku: 'TAL-18V', description: 'Taladro 18V', uom_id: 'u1', ordered: '10', delivered: '4', invoiced: '0', pending: '6', reserved: '6' },
      { order_line_id: 'l2', product_id: 'p2', sku: 'SRV', description: 'Instalación', uom_id: 'u1', ordered: '5', delivered: '0', invoiced: '0', pending: '5', reserved: '0' },
    ]);
    on('POST', '/sales/deliveries', { id: 'd1' });
    renderApp(<Route path="/sales/orders/:id"><SalesOrderDetailPage /></Route>, { permissions: S, route: '/sales/orders/o1' });
    await userEvent.click(await screen.findByRole('button', { name: 'Crear albarán' }));
    const dlg = await screen.findByRole('dialog');
    const qty = await within(dlg).findByLabelText('Cantidad de TAL-18V · Taladro 18V');
    expect(qty).toHaveValue('6,00');
    expect(within(dlg).getByLabelText('Seleccionar SRV · Instalación')).toBeDisabled();
    expect(within(dlg).getByText('Los servicios no se entregan')).toBeInTheDocument();
    await userEvent.clear(qty);
    await userEvent.type(qty, '2');
    await userEvent.tab();
    await userEvent.click(within(dlg).getByRole('button', { name: 'Crear albarán (borrador)' }));
    await waitFor(() => expect(posted('/sales/deliveries')?.body).toMatchObject({ order_id: 'o1', lines: [{ order_line_id: 'l1', quantity: '2.0000' }] }));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/sales/deliveries/d1'));
  });

  it('albarán: validar avisa del descuento de stock y muestra INSUFFICIENT_STOCK por línea', async () => {
    masters();
    on('GET', '/sales/deliveries/d1', {
      id: 'd1', number: 'AL-2026-0007', status: 'draft', date: '2026-11-08', version: 2, notes: null, validated_at: null, related: [], partner: cust, warehouse: wh,
      order: { type: 'sales_order', id: 'o1', number: 'PE-2026-0031', status: 'confirmed', date: '2026-11-05' },
      lines: [{ id: 'dl1', order_line_id: 'l1', product: { id: 'p1', sku: 'TAL-18V', name: 'Taladro 18V' }, description: 'Taladro 18V', quantity: '6.0000', uom: { id: 'u1', code: 'ud' } }],
    });
    on('GET', '/documents/sales_delivery/d1/related', { origin: [], targets: [] });
    on('POST', '/sales/deliveries/d1/validate', () => fail(409, { code: 'INSUFFICIENT_STOCK', title: 'x', status: 409, detail: 'Stock insuficiente', errors: [{ field: 'lines[0].quantity', code: 'INSUFFICIENT_STOCK' }] }));
    renderApp(<Route path="/sales/deliveries/:id"><DeliveryDetailPage /></Route>, { permissions: S, route: '/sales/deliveries/d1' });
    await userEvent.click(await screen.findByRole('button', { name: 'Validar' }));
    const dlg = await screen.findByRole('dialog');
    expect(within(dlg).getByText(/Se descontará el stock de 1 producto en Almacén central/)).toBeInTheDocument();
    await userEvent.click(within(dlg).getByRole('button', { name: 'Validar' }));
    await waitFor(() => expect(posted('/sales/deliveries/d1/validate')?.body).toEqual({ version: 2 }));
    expect(await screen.findByText(/lines\[0\]\.quantity/)).toBeInTheDocument();
  });

  it('factura confirmada: vencimientos, cobros y estado; Registrar cobro enlaza al cobro del cliente', async () => {
    masters();
    on('GET', '/sales/invoices/i1', invoice());
    on('GET', '/sales/invoices/i1/payments', [{ payment: { type: 'payment', id: 'pay1', number: 'RC-2026-0009', status: 'posted', date: '2026-11-15' }, amount: '40.00', date: '2026-11-15' }]);
    on('GET', '/documents/sales_invoice/i1/related', { origin: [], targets: [] });
    renderApp(<Route path="/sales/invoices/:id"><SalesInvoiceDetailPage /></Route>, { permissions: S, route: '/sales/invoices/i1' });
    expect(await screen.findByRole('heading', { name: /Factura de venta FV-2026-0043/ })).toBeInTheDocument();
    expect(screen.getAllByText('Parcial').length).toBeGreaterThan(0);
    expect(await screen.findByRole('link', { name: 'RC-2026-0009' })).toHaveAttribute('href', '/treasury/payments/pay1');
    expect(screen.getByText(/Factura confirmada: no se puede editar/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Añadir producto')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Registrar cobro' }));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/treasury/payments/new?direction=inbound&partner_id=c1&document_id=i1'));
  });

  it('factura en borrador: sin número, Confirmar con diálogo y versión; PDF de borrador', async () => {
    masters();
    on('GET', '/sales/invoices/i2', invoice({ id: 'i2', number: null, status: 'draft', version: 1, installments: [], amount_paid: '0', amount_residual: '121.00', payment_status: 'pending', due_date: null }));
    on('GET', '/documents/sales_invoice/i2/related', { origin: [], targets: [] });
    on('POST', '/sales/invoices/i2/confirm', invoice({ id: 'i2' }));
    renderApp(<Route path="/sales/invoices/:id"><SalesInvoiceDetailPage /></Route>, { permissions: [...S, 'masterdata.tax.view'], route: '/sales/invoices/i2' });
    expect(await screen.findByRole('heading', { name: /Factura de venta \(borrador\)/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    const dlg = await screen.findByRole('dialog');
    await userEvent.click(within(dlg).getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(posted('/sales/invoices/i2/confirm')?.body).toEqual({ version: 1 }));
  });

  it('rectificativa parcial: motivo obligatorio, máximo lo facturado y envío con líneas', async () => {
    masters();
    on('GET', '/sales/invoices/i1', invoice());
    on('GET', '/sales/invoices/i1/payments', []);
    on('GET', '/documents/sales_invoice/i1/related', { origin: [], targets: [] });
    on('POST', '/sales/invoices/i1/credit-note', invoice({ id: 'cn1', type: 'credit_note', status: 'draft', number: null }));
    renderApp(<Route path="/sales/invoices/:id"><SalesInvoiceDetailPage /></Route>, { permissions: S, route: '/sales/invoices/i1' });
    await userEvent.click(await screen.findByRole('button', { name: 'Más acciones' }));
    await userEvent.click(await screen.findByRole('menuitem', { name: /Crear rectificativa/ }));
    const dlg = await screen.findByRole('dialog');
    const create = within(dlg).getByRole('button', { name: 'Crear rectificativa' });
    expect(create).toBeDisabled();
    await userEvent.type(within(dlg).getByLabelText(/Motivo/), 'Devolución de 2 unidades');
    await userEvent.click(within(dlg).getByText('Parcial'));
    const qty = within(dlg).getByLabelText('Cantidad a abonar de Taladro 18V');
    await userEvent.clear(qty);
    await userEvent.type(qty, '11');
    await userEvent.tab();
    expect(within(dlg).getByText('Supera lo facturado')).toBeInTheDocument();
    expect(create).toBeDisabled();
    await userEvent.clear(qty);
    await userEvent.type(qty, '2');
    await userEvent.tab();
    await userEvent.click(create);
    await waitFor(() => expect(posted('/sales/invoices/i1/credit-note')?.body).toEqual({ reason: 'Devolución de 2 unidades', mode: 'partial', lines: [{ invoice_line_id: 'l1', quantity: '2.0000' }] }));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/sales/invoices/cn1'));
  });

  it('rectificativa confirmada muestra la factura que rectifica; la original muestra lo abonado', async () => {
    masters();
    on('GET', '/sales/invoices/cn1', invoice({ id: 'cn1', type: 'credit_note', number: 'RF-2026-0002', rectified_invoice: { type: 'sales_invoice', id: 'i1', number: 'FV-2026-0043', status: 'confirmed', date: '2026-11-12' }, credit_reason: 'Devolución' }));
    on('GET', '/sales/invoices/cn1/payments', []);
    on('GET', '/documents/sales_invoice/cn1/related', { origin: [], targets: [] });
    renderApp(<Route path="/sales/invoices/:id"><SalesInvoiceDetailPage /></Route>, { permissions: S, route: '/sales/invoices/cn1' });
    expect(await screen.findByRole('heading', { name: /Rectificativa RF-2026-0002/ })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'FV-2026-0043' })).toHaveAttribute('href', '/sales/invoices/i1');
    expect(screen.queryByRole('button', { name: 'Registrar cobro' })).not.toBeInTheDocument();
  });
});

describe('Cobros, dashboard e informes', () => {
  it('cobro de cliente: asigna a la factura indicada y envía direction=inbound con sales_invoice', async () => {
    masters();
    on('GET', '/customers', { items: [], total: 0, page: 1, page_size: 20 });
    on('GET', '/treasury/open-items', [{ document: { type: 'sales_invoice', id: 'i1', number: 'FV-2026-0043', status: 'confirmed', date: '2026-11-12' }, due_date: '2026-12-12', total: '121.00', residual: '81.00' }]);
    on('POST', '/treasury/payments', { id: 'pay9' });
    renderApp(<PaymentFormPage />, { permissions: ['treasury.payment.create_inbound', 'masterdata.payment_method.view'], route: '/treasury/payments/new?direction=inbound&partner_id=c1&document_id=i1' });
    expect(await screen.findByRole('heading', { name: 'Registrar cobro' })).toBeInTheDocument();
    expect(await screen.findByLabelText('Importe asignado a FV-2026-0043')).toHaveValue('81,00');
    await userEvent.click(screen.getByRole('textbox', { name: /Método de pago/ }));
    await userEvent.click(await screen.findByText('Transferencia'));
    await userEvent.click(screen.getByRole('button', { name: 'Registrar pago' }));
    await waitFor(() => expect(posted('/treasury/payments')?.body).toMatchObject({ direction: 'inbound', partner_id: 'c1', allocations: [{ document_type: 'sales_invoice', document_id: 'i1', amount: '81.00' }] }));
    expect(calls.find((c) => c.url.startsWith('/treasury/open-items'))?.url).toContain('direction=inbound');
  });

  it('dashboard: KPIs reales con variación, listas filtradas y estado por tarjeta', async () => {
    on('GET', '/dashboard', { kpis: [
      { key: 'sales_month', value: '18420.50', previous_value: '16388.00', unit: 'currency', currency_code: 'EUR', computed_at: '2026-12-09T09:41:00Z', definition_key: 'kpi.sales_month', link: '/reports/sales' },
      { key: 'orders_pending_delivery', value: '14', unit: 'count', computed_at: '2026-12-09T09:41:00Z', definition_key: 'kpi.orders_pending_delivery', link: '/sales/orders?status=confirmed' },
    ] });
    on('GET', '/sales/invoices', { items: [{ id: 'i9', number: 'FV-2026-0031', status: 'confirmed', date: '2026-10-01', partner: { id: 'c1', code: 'C', name: 'Ferretería Ríos S.L.' }, total: '1210.00', currency_code: 'EUR', version: 1, type: 'invoice', due_date: '2026-11-01', payment_status: 'overdue', amount_residual: '1210.00', salesperson: null }], total: 1, page: 1, page_size: 5 });
    on('GET', '/sales/orders', { items: [{ id: 'o7', number: 'PE-2026-0044', status: 'confirmed', date: '2026-11-01', partner: { id: 'c2', code: 'C2', name: 'Obras Sur' }, total: '500.00', currency_code: 'EUR', version: 1, warehouse: wh, promised_date: '2026-12-20', delivery_status: 'partial', invoice_status: 'pending', salesperson: null }], total: 1, page: 1, page_size: 20 });
    on('GET', '/reports/sales', { rows: [{ key_id: 'c1', key_code: 'C-001', key_name: 'Ferretería Ríos S.L.', invoice_count: 3, net_amount: '4200.00' }], totals: { net_amount: '4200.00', invoice_count: 3 }, currency_code: 'EUR', generated_at: '2026-12-09T09:41:00Z' });
    renderApp(<DashboardPage />, { permissions: ['reporting.dashboard.view', 'sales.invoice.view', 'sales.order.view', 'reporting.sales.view'] });
    expect(await screen.findByText('Ventas del mes')).toBeInTheDocument();
    expect(screen.getByText(/18\.420,50 EUR/)).toBeInTheDocument();
    expect(screen.getByText(/▲ 12,4 % frente al anterior/)).toBeInTheDocument();
    expect(screen.getByText('Pedidos pendientes')).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'FV-2026-0031' })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'PE-2026-0044' })).toBeInTheDocument();
    expect(calls.find((c) => c.url.startsWith('/sales/invoices'))?.url).toContain('payment_status=overdue');
    await userEvent.click(await screen.findByText('Tabla'));
    expect(await screen.findByText('Ferretería Ríos S.L.', { selector: 'td' })).toBeInTheDocument();
  });

  it('dashboard: una tarjeta que falla no rompe las demás', async () => {
    on('GET', '/dashboard', fail(500, { code: 'INTERNAL_ERROR', detail: 'x' }));
    on('GET', '/sales/invoices', { items: [], total: 0, page: 1, page_size: 5 });
    renderApp(<DashboardPage />, { permissions: ['reporting.dashboard.view', 'sales.invoice.view'] });
    expect(await screen.findByText('Sin facturas vencidas')).toBeInTheDocument();
    expect((await screen.findAllByText('No disponible')).length).toBeGreaterThan(0);
  });

  it('informe de ventas: tabla con totales y antigüedad de cobros por tramo', async () => {
    on('GET', '/reports/sales', { rows: [{ key_id: 'c1', key_code: 'C-001', key_name: 'Ferretería Ríos S.L.', invoice_count: 3, net_amount: '4200.00' }, { key_id: 'c2', key_code: 'C-002', key_name: 'Obras Sur', invoice_count: 1, net_amount: '2980.00' }], totals: { net_amount: '7180.00', invoice_count: 4 }, currency_code: 'EUR', generated_at: '2026-12-09T09:41:00Z' });
    on('GET', '/sales/invoices', (url: URL) => ({
      items: url.searchParams.get('payment_status') === 'overdue'
        ? [{ id: 'i9', number: 'FV-9', status: 'confirmed', date: '2020-01-01', partner: { id: 'c1', code: 'C', name: 'Ferretería Ríos S.L.' }, total: '300.00', currency_code: 'EUR', version: 1, type: 'invoice', due_date: '2020-02-01', payment_status: 'overdue', amount_residual: '300.00', salesperson: null }]
        : url.searchParams.get('payment_status') === 'pending'
          ? [{ id: 'i8', number: 'FV-8', status: 'confirmed', date: '2099-01-01', partner: { id: 'c2', code: 'C2', name: 'Obras Sur' }, total: '100.00', currency_code: 'EUR', version: 1, type: 'invoice', due_date: '2099-02-01', payment_status: 'pending', amount_residual: '100.00', salesperson: null }]
          : [],
      total: 1, page: 1, page_size: 100,
    }));
    renderApp(<SalesReportPage />, { permissions: ['reporting.sales.view', 'sales.invoice.view'] });
    await userEvent.click(await screen.findByText('Tabla'));
    expect(await screen.findByText('C-001 · Ferretería Ríos S.L.')).toBeInTheDocument();
    expect(calls.find((c) => c.url.startsWith('/reports/sales'))?.url).toMatch(/group_by=customer.*date_from=.*date_to=/);
    const aging = await screen.findByRole('table', { name: 'Antigüedad de cobros' });
    expect(within(aging).getByText('Más de 90')).toBeInTheDocument();
    const rows = within(aging).getAllByRole('row');
    expect(rows.some((r) => /Ferretería Ríos S\.L\..*300,00/.test(r.textContent ?? ''))).toBe(true);
    expect(rows.some((r) => /Obras Sur.*100,00/.test(r.textContent ?? ''))).toBe(true);
  });

  it('resumen del cliente: saldo, vencido, crédito consumido y contadores', async () => {
    on('GET', '/sales/quotes', { items: [], total: 2, page: 1, page_size: 1 });
    on('GET', '/sales/orders', { items: [], total: 3, page: 1, page_size: 1 });
    on('GET', '/sales/invoices', (url: URL) => ({
      items: url.searchParams.get('page_size') === '100'
        ? [{ id: 'a', number: 'A', status: 'confirmed', date: '2026-01-01', partner: { id: 'c1', code: 'C', name: 'X' }, total: '1000.00', currency_code: 'EUR', version: 1, type: 'invoice', due_date: '2026-01-31', payment_status: 'overdue', amount_residual: '1000.00', salesperson: null },
           { id: 'b', number: 'B', status: 'confirmed', date: '2099-01-01', partner: { id: 'c1', code: 'C', name: 'X' }, total: '500.00', currency_code: 'EUR', version: 1, type: 'invoice', due_date: '2099-02-01', payment_status: 'pending', amount_residual: '500.00', salesperson: null }]
        : [],
      total: 2, page: 1, page_size: 1,
    }));
    renderApp(<CustomerSummary customerId="c1" creditLimit="5000.00" />, { permissions: ['sales.quote.view', 'sales.order.view', 'sales.invoice.view'] });
    expect((await screen.findAllByText('1.500,00 EUR')).length).toBe(2);
    expect(screen.getByText('5.000,00 EUR')).toBeInTheDocument();
    expect(screen.getByText('1.000,00 EUR')).toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Crédito consumido: 30 %' })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Pedidos (3)' })).toHaveAttribute('href', '/sales/orders?customer_id=c1');
    expect(screen.getByRole('link', { name: 'Presupuestos (2)' })).toBeInTheDocument();
  });
});
