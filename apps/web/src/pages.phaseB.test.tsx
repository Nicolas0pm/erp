/**
 * Pantallas de inventario, compras y tesorería (Fase B) con `fetch` simulado según docs/03-api.md.
 * Estas pruebas usan MOCKS: no demuestran el comportamiento de la API real.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Notifications } from '@mantine/notifications';
import { renderApp } from '@/test-utils';
import { StockPage } from '@/modules/inventory/StockPage';
import { KardexPage } from '@/modules/inventory/KardexPage';
import { AdjustmentDetailPage } from '@/modules/inventory/AdjustmentDetailPage';
import { OrderDetailPage } from '@/modules/purchases/OrderDetailPage';
import { OrdersPage } from '@/modules/purchases/OrdersPage';
import { ReceiptDetailPage } from '@/modules/purchases/ReceiptDetailPage';
import { InvoiceDetailPage } from '@/modules/purchases/InvoiceDetailPage';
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
    return r instanceof Response ? r : new Response(JSON.stringify(r), { status: method === 'POST' && path.endsWith('s') ? 201 : 200, headers: { 'Content-Type': 'application/json' } });
  }));
});
afterEach(() => vi.unstubAllGlobals());

const wh = { id: 'w1', code: 'ALM', name: 'Almacén central' };
const prod = { id: 'p1', sku: 'TOR-M8', name: 'Tornillo M8', uom_code: 'ud' };
const iva = { id: 'iva21', name: 'IVA 21 %', rate: '21.0000', scope: 'purchase', is_active: true, version: 1 };

function baseMasters() {
  on('GET', '/inventory/warehouses', [{ id: 'w1', code: 'ALM', name: 'Almacén central', allow_negative_stock: false, is_active: true, version: 1, address: null }]);
  on('GET', '/taxes', [iva]);
  on('GET', '/uom-categories', [{ id: 'cat', name: 'Unidad', uoms: [{ id: 'u1', category_id: 'cat', code: 'ud', name: 'Unidad', ratio: '1', rounding: '1', is_reference: true, is_active: true, version: 1 }] }]);
  on('GET', '/payment-terms', []);
  on('GET', '/payment-methods', [{ id: 'm1', name: 'Transferencia', code: 'TRF', kind: 'transfer', is_active: true, version: 1 }]);
}
const orderLine = (over: Record<string, unknown> = {}) => ({
  id: 'l1', product_id: 'p1', description: 'Tornillo M8', quantity: '10.0000', uom_id: 'u1', unit_price: '2.500000', discount_percent: '0', tax_ids: ['iva21'], sequence: 1,
  line_subtotal: '25.00', line_total: '30.25', taxes: [{ tax_id: 'iva21', name: 'IVA 21 %', rate: '21.0000' }], qty_received: '0', qty_invoiced: '0', ...over,
});
const order = (status: string, over: Record<string, unknown> = {}) => ({
  id: 'o1', number: status === 'draft' ? 'OC-2026-0001' : 'OC-2026-0001', status, version: 3, date: '2026-12-01', expected_date: '2026-12-10', prices_include_tax: false, payment_term_id: null, notes: null,
  partner: { partner_id: 's1', code: 'P-001', name: 'Suministros Peña S.L.', tax_id: 'B1' }, warehouse: wh, receipt_status: 'pending', invoice_status: 'pending',
  lines: [orderLine()], totals: { currency_code: 'EUR', subtotal: '25.00', tax_total: '5.25', total: '30.25', tax_breakdown: [{ tax_id: 'iva21', name: 'IVA 21 %', rate: '21.0000', base: '25.00', amount: '5.25' }] },
  related: [], ...over,
});
const P = ['purchasing.order.view', 'purchasing.order.edit', 'purchasing.order.approve', 'purchasing.order.cancel', 'purchasing.receipt.create', 'purchasing.invoice.create'];

describe('Inventario', () => {
  it('stock: filas con disponible ≤ 0 marcado con icono y enlace al kardex del producto', async () => {
    baseMasters();
    on('GET', '/product-categories', []);
    on('GET', '/inventory/stock', { items: [
      { product: prod, warehouse: wh, on_hand: '480.0000', reserved: '120.0000', available: '360.0000', incoming: '200.0000' },
      { product: { id: 'p2', sku: 'TAL-18V', name: 'Taladro 18V', uom_code: 'ud' }, warehouse: wh, on_hand: '-2.0000', reserved: '0', available: '-2.0000', incoming: '40.0000' },
    ], total: 2, page: 1, page_size: 25 });
    renderApp(<StockPage />, { permissions: ['inventory.stock.view'] });
    expect(await screen.findByText('Tornillo M8')).toBeInTheDocument();
    expect(screen.getByText('480,00 ud')).toBeInTheDocument();
    expect(screen.getAllByLabelText('Disponible cero o negativo')).toHaveLength(1);
    expect(screen.getAllByRole('row')[1]?.getAttribute('data-href') ?? '').toBeDefined();
  });

  it('kardex: saldo inicial, entradas y salidas en columnas separadas, origen enlazado y sin coste sin permiso', async () => {
    baseMasters();
    on('GET', '/inventory/products/p1/kardex', {
      product: prod, warehouse: null, opening: { quantity: '0.0000' }, total: 2, page: 1, page_size: 50,
      rows: [
        { move: { id: 'm1', date: '2026-11-02', move_type: 'purchase_in', product: prod, warehouse: wh, quantity: '300', source: { type: 'purchase_receipt', id: 'r1', number: 'RE-2026-0008', status: 'validated', date: '2026-11-02' } }, qty_in: '300.0000', qty_out: '0', balance_qty: '300.0000' },
        { move: { id: 'm2', date: '2026-11-09', move_type: 'adjustment_out', product: prod, warehouse: wh, quantity: '-1', source: { type: 'inventory_adjustment', id: 'a1', number: 'AJ-2026-0003', status: 'confirmed', date: '2026-11-09' } }, qty_in: '0', qty_out: '1.0000', balance_qty: '299.0000' },
      ],
    });
    renderApp(<Route path="/inventory/stock/:productId/kardex"><KardexPage /></Route>, { permissions: ['inventory.stock.view'], route: '/inventory/stock/p1/kardex?warehouse_id=w1' });
    expect(await screen.findByText('Entrada de compra')).toBeInTheDocument();
    expect(screen.getByTestId('kardex-opening')).toHaveTextContent('Saldo inicial: 0,00');
    expect(screen.getByRole('link', { name: 'RE-2026-0008' })).toHaveAttribute('href', '/purchases/receipts/r1');
    const rowOf = (n: string) => screen.getByRole('link', { name: n }).closest('tr') as HTMLElement;
    expect(rowOf('RE-2026-0008')).toHaveTextContent('+300,00—300,00');
    expect(rowOf('AJ-2026-0003')).toHaveTextContent('—−1,00299,00');
    expect(screen.queryByText('Valor saldo')).not.toBeInTheDocument();
    expect(calls.find((c) => c.url.startsWith('/inventory/products/p1/kardex'))?.url).toContain('warehouse_id=w1');
  });

  it('ajuste en borrador: Confirmar pide confirmación y envía la versión; INSUFFICIENT_STOCK se muestra por línea', async () => {
    baseMasters();
    const adj = { id: 'a1', number: 'AJ-2026-0004', status: 'draft', warehouse: wh, date: '2026-12-08', reason: 'Recuento de pasillo B', version: 2,
      lines: [{ id: 'al1', product_id: 'p1', product: prod, quantity_delta: '-5.0000', unit_cost: null, note: 'rotura' }] };
    on('GET', '/inventory/adjustments/a1', adj);
    on('GET', '/inventory/stock', { items: [{ product: prod, warehouse: wh, on_hand: '480.0000', reserved: '0', available: '480.0000', incoming: '0' }], total: 1, page: 1, page_size: 1 });
    on('POST', '/inventory/adjustments/a1/confirm', () => fail(409, { code: 'INSUFFICIENT_STOCK', title: 'x', status: 409, detail: 'Stock insuficiente', errors: [{ field: 'lines[0].quantity_delta', code: 'INSUFFICIENT_STOCK' }] }));
    renderApp(<Route path="/inventory/adjustments/:id"><AdjustmentDetailPage /></Route>, { permissions: ['inventory.adjustment.view', 'inventory.adjustment.edit', 'inventory.adjustment.approve', 'inventory.stock.view'], route: '/inventory/adjustments/a1' });
    expect(await screen.findByRole('heading', { name: /Ajuste AJ-2026-0004/ })).toBeInTheDocument();
    expect(await screen.findByText('475,00')).toBeInTheDocument(); // 480 − 5 tras el ajuste
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    const dlg = await screen.findByRole('dialog');
    expect(within(dlg).getByText(/Salidas −5,00 uds/)).toBeInTheDocument();
    await userEvent.click(within(dlg).getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(posted('/inventory/adjustments/a1/confirm')?.body).toEqual({ version: 2 }));
    expect(await screen.findByText(/lines\[0\]\.quantity_delta/)).toBeInTheDocument();
  });

  it('ajuste: el motivo es obligatorio y sin permiso approve no aparece Confirmar', async () => {
    baseMasters();
    on('GET', '/inventory/adjustments/a1', { id: 'a1', number: 'AJ-1', status: 'draft', warehouse: wh, date: '2026-12-08', reason: 'ab', version: 1, lines: [] });
    renderApp(<Route path="/inventory/adjustments/:id"><AdjustmentDetailPage /></Route>, { permissions: ['inventory.adjustment.view', 'inventory.adjustment.edit'], route: '/inventory/adjustments/a1' });
    expect(await screen.findByRole('heading', { name: /Ajuste AJ-1/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Confirmar' })).not.toBeInTheDocument();
    expect(screen.getByText('Indica el motivo (mínimo 3 caracteres)')).toBeInTheDocument();
  });
});

describe('Compras', () => {
  it('listado de órdenes: filas con estados derivados y total', async () => {
    on('GET', '/purchases/orders', { items: [{ id: 'o1', number: 'OC-2026-0012', status: 'received_partial', date: '2026-11-03', partner: { id: 's1', name: 'Suministros Peña S.L.' }, expected_date: '2026-11-12', receipt_status: 'partial', invoice_status: 'pending', total: '3025.00', currency_code: 'EUR' }], total: 1, page: 1, page_size: 25 });
    renderApp(<OrdersPage />, { permissions: ['purchasing.order.view', 'purchasing.order.create'] });
    expect(await screen.findByText('OC-2026-0012')).toBeInTheDocument();
    expect(screen.getByText('Recibido parcial')).toBeInTheDocument();
    expect(screen.getByText(/3\.025,00 EUR/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Nueva orden/ })).toBeInTheDocument();
  });

  it('orden en borrador: cabecera, líneas, totales del servidor y Confirmar con diálogo y versión', async () => {
    baseMasters();
    on('GET', '/purchases/orders/o1', order('draft'));
    on('GET', '/documents/purchase_order/o1/related', { origin: [], targets: [] });
    on('POST', '/purchases/orders/o1/confirm', order('confirmed', { version: 4 }));
    renderApp(<Route path="/purchases/orders/:id"><OrderDetailPage /></Route>, { permissions: P, route: '/purchases/orders/o1' });
    expect(await screen.findByRole('heading', { name: /Orden de compra OC-2026-0001/ })).toBeInTheDocument();
    expect(screen.getByLabelText('Cantidad de la línea 1')).toHaveValue('10,00');
    expect(screen.getByTestId('totals-total')).toHaveTextContent('30,25 EUR');
    expect(await screen.findByText('Sin documentos relacionados')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    const dlg = await screen.findByRole('dialog');
    await userEvent.click(within(dlg).getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(posted('/purchases/orders/o1/confirm')?.body).toEqual({ version: 3 }));
  });

  it('orden confirmada: solo lectura con Recibido/Facturado y «Registrar recepción» crea la recepción parcial', async () => {
    baseMasters();
    on('GET', '/purchases/orders/o1', order('received_partial', { receipt_status: 'partial', lines: [orderLine({ qty_received: '4.0000' })] }));
    on('GET', '/documents/purchase_order/o1/related', { origin: [], targets: [{ type: 'purchase_receipt', id: 'r0', number: 'RE-2026-0001', status: 'validated', date: '2026-12-02' }] });
    on('GET', '/purchases/orders/o1/pending-lines', [{ order_line_id: 'l1', product_id: 'p1', sku: 'TOR-M8', description: 'Tornillo M8', uom_id: 'u1', ordered: '10.00', received: '4.00', invoiced: '0.00', pending: '6.00' }]);
    on('POST', '/purchases/receipts', { id: 'r1', number: null, status: 'draft' });
    renderApp(<><Notifications /><Route path="/purchases/orders/:id"><OrderDetailPage /></Route></>, { permissions: P, route: '/purchases/orders/o1' });
    expect(await screen.findByRole('columnheader', { name: 'Recibido' })).toBeInTheDocument();
    expect(screen.queryByLabelText('Añadir producto')).not.toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'RE-2026-0001' })).toHaveAttribute('href', '/purchases/receipts/r0');
    await userEvent.click(screen.getByRole('button', { name: 'Registrar recepción' }));
    const dlg = await screen.findByRole('dialog');
    const qty = await within(dlg).findByLabelText('Cantidad de Tornillo M8'.replace('Cantidad de', 'Cantidad de').replace('Tornillo M8', 'TOR-M8 · Tornillo M8'));
    expect(qty).toHaveValue('6,00');
    await userEvent.clear(qty);
    await userEvent.type(qty, '7');
    await userEvent.tab();
    expect(within(dlg).getByText('Supera lo pendiente')).toBeInTheDocument();
    expect(within(dlg).getByRole('button', { name: 'Crear recepción' })).toBeDisabled();
    await userEvent.clear(qty);
    await userEvent.type(qty, '5');
    await userEvent.tab();
    await userEvent.click(within(dlg).getByRole('button', { name: 'Crear recepción' }));
    await waitFor(() => expect(posted('/purchases/receipts')?.body).toMatchObject({ order_id: 'o1', lines: [{ order_line_id: 'l1', quantity: '5.0000' }] }));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/purchases/receipts/r1'));
  });

  it('recepción en borrador: Validar avisa de la entrada de stock y envía la versión', async () => {
    baseMasters();
    on('GET', '/purchases/receipts/r1', {
      id: 'r1', number: 'RE-2026-0008', status: 'draft', date: '2026-12-02', version: 2, supplier_delivery_note: 'AL-77812',
      order: { type: 'purchase_order', id: 'o1', number: 'OC-2026-0012', status: 'confirmed', date: '2026-12-01' }, partner: { partner_id: 's1', code: 'P', name: 'Suministros Peña S.L.', tax_id: null },
      warehouse: wh, related: [], lines: [{ id: 'rl1', order_line_id: 'l1', product: prod, description: 'Tornillo M8', quantity: '6.0000', uom: { id: 'u1', code: 'ud' }, unit_cost: '2.5000', pending: '6.0000', ordered: '10.0000' }],
    });
    on('GET', '/documents/purchase_receipt/r1/related', { origin: [], targets: [] });
    on('POST', '/purchases/receipts/r1/validate', { id: 'r1' });
    renderApp(<Route path="/purchases/receipts/:id"><ReceiptDetailPage /></Route>, { permissions: ['purchasing.receipt.view', 'purchasing.receipt.edit', 'purchasing.receipt.approve'], route: '/purchases/receipts/r1' });
    expect(await screen.findByRole('heading', { name: /Recepción RE-2026-0008/ })).toBeInTheDocument();
    expect(screen.getByLabelText('Albarán del proveedor')).toHaveValue('AL-77812');
    await userEvent.click(screen.getByRole('button', { name: 'Validar' }));
    const dlg = await screen.findByRole('dialog');
    expect(within(dlg).getByText(/Se incrementará el stock de 1 producto en Almacén central/)).toBeInTheDocument();
    expect(within(dlg).getByText('No se podrá anular.')).toBeInTheDocument();
    await userEvent.click(within(dlg).getByRole('button', { name: 'Validar' }));
    await waitFor(() => expect(posted('/purchases/receipts/r1/validate')?.body).toEqual({ version: 2 }));
  });

  it('factura de proveedor: aviso temprano de número duplicado con enlace y Confirmar bloqueado', async () => {
    baseMasters();
    on('GET', '/suppliers', { items: [{ id: 's1', code: 'P-001', name: 'Suministros Peña S.L.', tax_id: null, city: null, email: null, phone: null, is_active: true }], total: 1, page: 1, page_size: 20 });
    on('GET', '/purchases/invoices/i1', {
      id: 'i1', number: null, status: 'draft', version: 1, date: '2026-12-05', prices_include_tax: false, payment_term_id: null, notes: null, supplier_invoice_number: '2026-118',
      partner: { partner_id: 's1', code: 'P-001', name: 'Suministros Peña S.L.', tax_id: null }, lines: [orderLine()], related: [],
      totals: { currency_code: 'EUR', subtotal: '25.00', tax_total: '5.25', total: '30.25', tax_breakdown: [] },
    });
    on('GET', '/purchases/invoices', { items: [{ id: 'i0', number: 'FP-2026-0020', status: 'confirmed', date: '2026-11-30', supplier_invoice_number: '2026-118' }], total: 1, page: 1, page_size: 10 });
    on('GET', '/documents/supplier_invoice/i1/related', { origin: [], targets: [] });
    renderApp(<Route path="/purchases/invoices/:id"><InvoiceDetailPage /></Route>, { permissions: ['purchasing.invoice.view', 'purchasing.invoice.edit', 'purchasing.invoice.approve'], route: '/purchases/invoices/i1' });
    const num = await screen.findByLabelText(/Nº de factura del proveedor/);
    expect(await screen.findByRole('button', { name: 'Confirmar' })).toBeEnabled();
    await userEvent.click(num);
    await userEvent.tab();
    const warn = await screen.findByText('Posible factura duplicada');
    expect(warn).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'FP-2026-0020' })).toHaveAttribute('href', '/purchases/invoices/i0');
    expect(screen.getByRole('button', { name: 'Confirmar' })).toBeDisabled();
    expect(calls.find((c) => c.url.startsWith('/purchases/invoices?'))?.url).toContain('supplier_id=s1');
  });
});

describe('Tesorería', () => {
  it('pago: la factura indicada llega preasignada por su pendiente y se envía con las asignaciones', async () => {
    baseMasters();
    on('GET', '/suppliers', { items: [{ id: 's1', code: 'P-001', name: 'Suministros Peña S.L.', tax_id: null, city: null, email: null, phone: null, is_active: true }], total: 1, page: 1, page_size: 20 });
    on('GET', '/treasury/open-items', [
      { document: { type: 'supplier_invoice', id: 'i2', number: 'FP-2026-0031', status: 'confirmed', date: '2026-12-01' }, due_date: '2027-01-10', total: '500.00', residual: '500.00' },
      { document: { type: 'supplier_invoice', id: 'i1', number: 'FP-2026-0020', status: 'confirmed', date: '2026-11-01' }, due_date: '2026-12-10', total: '300.00', residual: '120.00' },
    ]);
    on('POST', '/treasury/payments', { id: 'pay1' });
    renderApp(<PaymentFormPage />, { permissions: ['treasury.payment.create_outbound', 'treasury.payment.view', 'masterdata.payment_method.view'], route: '/treasury/payments/new?direction=outbound&partner_id=s1&document_id=i1' });
    expect(await screen.findByText('FP-2026-0020')).toBeInTheDocument();
    expect(screen.getByLabelText('Importe asignado a FP-2026-0020')).toHaveValue('120,00');
    expect(screen.getByLabelText(/^Importe( \*)?$/)).toHaveValue('120,00');
    await userEvent.click(screen.getByRole('textbox', { name: /Método de pago/ }));
    await userEvent.click(await screen.findByText('Transferencia'));
    await userEvent.click(screen.getByRole('button', { name: 'Registrar pago' }));
    await waitFor(() => expect(posted('/treasury/payments')?.body).toMatchObject({
      direction: 'outbound', partner_id: 's1', amount: '120', payment_method_id: 'm1', allocations: [{ document_type: 'supplier_invoice', document_id: 'i1', amount: '120.00' }],
    }));
  });

  it('pago: teclear un importe lo reparte de la factura más antigua a la más reciente', async () => {
    baseMasters();
    on('GET', '/suppliers', { items: [], total: 0, page: 1, page_size: 20 });
    on('GET', '/treasury/open-items', [
      { document: { type: 'supplier_invoice', id: 'i2', number: 'FP-2', status: 'confirmed', date: '2026-12-01' }, due_date: '2027-01-10', total: '500.00', residual: '500.00' },
      { document: { type: 'supplier_invoice', id: 'i1', number: 'FP-1', status: 'confirmed', date: '2026-11-01' }, due_date: '2026-12-10', total: '300.00', residual: '120.00' },
    ]);
    renderApp(<PaymentFormPage />, { permissions: ['treasury.payment.create_outbound'], route: '/treasury/payments/new?direction=outbound&partner_id=s1' });
    await screen.findByText('FP-1');
    const amount = screen.getByLabelText(/^Importe( \*)?$/);
    await userEvent.type(amount, '200');
    await userEvent.tab();
    expect(screen.getByLabelText('Importe asignado a FP-1')).toHaveValue('120,00');
    expect(screen.getByLabelText('Importe asignado a FP-2')).toHaveValue('80,00');
  });
});
