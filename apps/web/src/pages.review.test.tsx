/** Ajustes de contrato tras la ronda de seguridad y revisión del backend (errores nuevos, rectificativa en borrador). */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Notifications } from '@mantine/notifications';
import { useQuery } from '@tanstack/react-query';
import i18n from '@/i18n';
import { ApiError } from '@/api/http';
import { errorMessage } from '@/shared/lib/errors';
import { useActionMutation } from '@/shared/hooks/useActionMutation';
import { renderApp } from '@/test-utils';
import { SalesInvoiceDetailPage } from '@/modules/sales/SalesInvoiceDetailPage';
import { Route } from './test-route';

type Handler = (url: URL, init: RequestInit) => unknown;
const routes = new Map<string, Handler>();
const calls: { method: string; url: string; body: unknown }[] = [];
const on = (method: string, path: string, h: Handler | unknown) => routes.set(`${method} ${path}`, typeof h === 'function' ? (h as Handler) : () => h);
beforeEach(() => {
  routes.clear();
  calls.length = 0;
  vi.stubGlobal('fetch', vi.fn(async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, 'http://localhost');
    const method = init.method ?? 'GET';
    const path = url.pathname.replace('/api/v1', '');
    calls.push({ method, url: path + url.search, body: init.body ? JSON.parse(String(init.body)) : undefined });
    const h = routes.get(`${method} ${path}`);
    if (!h) return new Response(JSON.stringify({ code: 'NOT_FOUND', detail: `sin mock ${method} ${path}` }), { status: 404 });
    return new Response(JSON.stringify(h(url, init)), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
});
afterEach(() => vi.unstubAllGlobals());

describe('mensajes de error nuevos', () => {
  const t = i18n.t.bind(i18n);
  it('CANNOT_GRANT muestra qué permisos faltan', () => {
    const e = new ApiError(403, { code: 'CANNOT_GRANT', codes: ['core.role.edit', 'sales.invoice.approve'] });
    expect(errorMessage(t, e)).toBe('No puedes conceder ni retirar permisos que tú no tienes: core.role.edit, sales.invoice.approve');
  });
  it.each([
    ['USER_IN_OTHER_COMPANY', /otra empresa/], ['TARGET_MORE_PRIVILEGED', /más privilegios/], ['CANNOT_EDIT_OWN_ROLES', /tus propios roles/], ['PAYLOAD_TOO_LARGE', /demasiado grande/],
    ['CREDIT_TERMS_CHANGED', /condiciones/], ['CREDIT_LINE_WITHOUT_ORIGIN', /línea de la factura original/], ['CREDIT_DATE_BEFORE_ORIGINAL', /anterior a la de la factura original/],
    ['CREDIT_EXCEEDS_INVOICED', /cantidad, precio o importe/], ['CONCURRENT_MODIFICATION', /Reintenta/],
  ])('%s tiene mensaje en español', (code, re) => {
    expect(errorMessage(t, new ApiError(409, { code }))).toMatch(re);
  });
});

describe('CONCURRENT_MODIFICATION', () => {
  it('la acción fallida ofrece Reintentar y vuelve a ejecutarse', async () => {
    const fn = vi.fn().mockRejectedValueOnce(new ApiError(409, { code: 'CONCURRENT_MODIFICATION' }, 1)).mockResolvedValue('ok');
    function Probe() {
      const m = useActionMutation({ mutationFn: fn, successMessage: 'Hecho' });
      useQuery({ queryKey: ['x'], queryFn: () => 1 });
      return <button type="button" onClick={() => m.mutate()}>lanzar</button>;
    }
    renderApp(<><Notifications /><Probe /></>);
    await userEvent.click(screen.getByRole('button', { name: 'lanzar' }));
    const retry = await screen.findByRole('button', { name: 'Reintentar' });
    expect(screen.getByText(/Otra operación simultánea/)).toBeInTheDocument();
    await userEvent.click(retry);
    await waitFor(() => expect(fn).toHaveBeenCalledTimes(2));
  });
});

describe('rectificativa en borrador', () => {
  const totals = { currency_code: 'EUR', subtotal: '60.00', tax_total: '12.60', total: '72.60', tax_breakdown: [] };
  const base = (over: Record<string, unknown>) => ({
    id: 'cn1', number: null, status: 'draft', version: 1, type: 'credit_note', partner_id: 'c1', date: '2026-12-01', currency_code: 'EUR', prices_include_tax: false, payment_term_id: null, payment_method_id: null,
    notes: null, internal_notes: null, partner: { partner_id: 'c1', code: 'C-001', name: 'Ferretería Ríos S.L.', tax_id: null, address: null }, totals, related: [], series: null, fiscal_year_code: null,
    rectified_invoice: { type: 'sales_invoice', id: 'i1', number: 'FV-1', status: 'confirmed', date: '2026-11-12' }, credit_reason: 'Devolución', confirmed_at: null, due_date: null, installments: [],
    amount_paid: '0', amount_credited: '0', amount_residual: '0', payment_status: 'pending', salesperson: null, ...over,
  });
  const ln = (id: string, qty: string, price: string, extra: Record<string, unknown> = {}) => ({
    id, product_id: 'p1', description: 'Taladro 18V', quantity: qty, uom_id: 'u1', unit_price: price, discount_percent: '0', tax_ids: ['iva21'], sequence: 1, line_subtotal: '60.00', line_total: '72.60',
    taxes: [{ tax_id: 'iva21', name: 'IVA 21 %', rate: '21.0000' }], order_line_id: null, delivery_line_id: null, rectified_line_id: null, ...extra,
  });
  function mocks() {
    on('GET', '/inventory/warehouses', []);
    on('GET', '/taxes', [{ id: 'iva21', name: 'IVA 21 %', rate: '21.0000', scope: 'sale', is_active: true, version: 1 }]);
    on('GET', '/uom-categories', [{ id: 'cat', name: 'U', uoms: [{ id: 'u1', category_id: 'cat', code: 'ud', name: 'Unidad', ratio: '1', rounding: '1', is_reference: true, is_active: true, version: 1 }] }]);
    on('GET', '/payment-terms', []);
    on('GET', '/sales/invoices/cn1', base({ lines: [ln('cl1', '2.0000', '30.000000', { rectified_line_id: 'ol1' })] }));
    on('GET', '/sales/invoices/i1', base({ id: 'i1', type: 'invoice', status: 'confirmed', number: 'FV-1', rectified_invoice: null, lines: [ln('ol1', '3.0000', '30.000000')] }));
    on('GET', '/documents/sales_invoice/cn1/related', { origin: [], targets: [] });
  }
  const perms = ['sales.invoice.view', 'sales.invoice.edit', 'sales.invoice.approve', 'masterdata.tax.view'];

  it('solo permite editar cantidad y precio; sin alta, duplicado, borrado ni cambio de producto, impuestos o modo de precios', async () => {
    mocks();
    renderApp(<Route path="/sales/invoices/:id"><SalesInvoiceDetailPage /></Route>, { permissions: perms, route: '/sales/invoices/cn1' });
    expect(await screen.findByRole('heading', { name: /Rectificativa/ })).toBeInTheDocument();
    expect(screen.getByText(/solo puedes reducir la cantidad y el precio/)).toBeInTheDocument();
    expect(screen.queryByLabelText('Añadir producto')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Eliminar la línea 1' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Duplicar la línea 1' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('Producto de la línea 1')).toBeDisabled();
    expect(screen.getByLabelText('Descripción de la línea 1')).toHaveAttribute('readonly');
    expect(screen.getByLabelText('Descuento de la línea 1')).toHaveAttribute('readonly');
    expect(screen.getByRole('button', { name: 'Impuestos de la línea 1' })).toBeDisabled();
    expect(screen.getByLabelText('Cantidad de la línea 1')).not.toHaveAttribute('readonly');
    expect(screen.getByLabelText('Precio de la línea 1')).not.toHaveAttribute('readonly');
    expect(screen.getByRole('radio', { name: 'Impuestos incluidos' })).toBeDisabled();
    await userEvent.click(screen.getByLabelText('Cantidad de la línea 1'));
    await userEvent.keyboard('{Control>}{Enter}{/Control}{Control>}d{/Control}');
    expect(screen.getAllByLabelText(/^Cantidad de la línea/)).toHaveLength(1);
  });

  it('cantidad o precio por encima de la factura original: error en la línea y no se puede guardar ni confirmar', async () => {
    mocks();
    renderApp(<Route path="/sales/invoices/:id"><SalesInvoiceDetailPage /></Route>, { permissions: perms, route: '/sales/invoices/cn1' });
    const qty = await screen.findByLabelText('Cantidad de la línea 1');
    await waitFor(() => expect(calls.some((c) => c.url === '/sales/invoices/i1')).toBe(true));
    await userEvent.clear(qty);
    await userEvent.type(qty, '4');
    await userEvent.tab();
    expect(await screen.findByTestId('lines-errors')).toHaveTextContent('Supera lo facturado');
    expect(screen.getByRole('button', { name: 'Guardar' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Confirmar' })).toBeDisabled();
    await userEvent.clear(qty);
    await userEvent.type(qty, '1');
    await userEvent.tab();
    const price = screen.getByLabelText('Precio de la línea 1');
    await userEvent.clear(price);
    await userEvent.type(price, '31');
    await userEvent.tab();
    expect(await screen.findByTestId('lines-errors')).toHaveTextContent('El precio supera el de la factura original');
    await userEvent.clear(price);
    await userEvent.type(price, '25');
    await userEvent.tab();
    await waitFor(() => expect(screen.getByRole('button', { name: 'Guardar' })).toBeEnabled());
    expect(within(document.body).queryByTestId('lines-errors')).not.toBeInTheDocument();
  });
});
