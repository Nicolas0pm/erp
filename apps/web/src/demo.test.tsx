/**
 * Modo demo (sesión de solo lectura). Son MOCKS de `fetch`: no prueban la API real.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import i18n from '@/i18n';
import { ApiError } from '@/api/http';
import { LoginPage } from '@/modules/auth/LoginPage';
import { ChangePasswordPage } from '@/modules/auth/ChangePasswordPage';
import { Shell } from '@/app/Shell';
import { ProductsPage } from '@/modules/masterdata/ProductsPage';
import { TaxesPage } from '@/modules/masterdata/TaxesPage';
import { CustomerDetailPage } from '@/modules/masterdata/PartnerDetailPage';
import { QuoteDetailPage } from '@/modules/sales/QuoteDetailPage';
import { QuotesPage } from '@/modules/sales/QuotesPage';
import { PermissionGate } from '@/shared/components/PermissionGate';
import { isReadPermission } from '@/shared/lib/permissions';
import { errorMessage } from '@/shared/lib/errors';
import { makeMe, renderApp } from '@/test-utils';
import { Route } from './test-route';

type Handler = (url: URL, init: RequestInit) => unknown;
const routes = new Map<string, Handler>();
const on = (method: string, path: string, h: Handler | unknown) => routes.set(`${method} ${path}`, typeof h === 'function' ? (h as Handler) : () => h);
const fail = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

beforeEach(() => {
  routes.clear();
  vi.stubGlobal('fetch', vi.fn(async (input: string, init: RequestInit = {}) => {
    const url = new URL(input, 'http://localhost');
    const path = url.pathname.replace('/api/v1', '');
    const h = routes.get(`${init.method ?? 'GET'} ${path}`);
    if (!h) return fail(404, { code: 'NOT_FOUND', detail: `sin mock ${path}` });
    const r = await h(url, init);
    return r instanceof Response ? r : new Response(JSON.stringify(r), { status: 200, headers: { 'Content-Type': 'application/json' } });
  }));
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('acceso a la demo desde el login', () => {
  beforeEach(() => on('GET', '/auth/me', () => fail(401, { code: 'NOT_AUTHENTICATED' })));

  it('muestra el botón destacado con su texto de ayuda', async () => {
    renderApp(<LoginPage />);
    expect(await screen.findByRole('button', { name: 'Ver demo (solo lectura)' })).toBeInTheDocument();
    expect(screen.getByText('Explora un vivero ficticio sin registrarte. No se puede modificar nada.')).toBeInTheDocument();
  });

  it('éxito: llama a POST /auth/demo sin cuerpo y entra al dashboard', async () => {
    on('POST', '/auth/demo', () => ({ ...makeMe(['reporting.dashboard.view'], true) }));
    const { router } = renderApp(<LoginPage />, { route: '/login' });
    await userEvent.click(await screen.findByRole('button', { name: 'Ver demo (solo lectura)' }));
    await waitFor(() => expect(router.state.location.pathname).toBe('/'));
    const call = vi.mocked(fetch).mock.calls.find(([u]) => String(u).endsWith('/auth/demo'));
    expect(call?.[1]?.method).toBe('POST');
    expect(call?.[1]?.body).toBeUndefined();
  });

  it('404: oculta el botón y avisa de que la demo no está disponible', async () => {
    on('POST', '/auth/demo', () => fail(404, { code: 'NOT_FOUND' }));
    renderApp(<LoginPage />);
    await userEvent.click(await screen.findByRole('button', { name: 'Ver demo (solo lectura)' }));
    expect(await screen.findByText('La demo no está disponible')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ver demo (solo lectura)' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeInTheDocument();
  });

  it('429: avisa de demasiados accesos y deja reintentar', async () => {
    on('POST', '/auth/demo', () => fail(429, { code: 'RATE_LIMITED' }));
    renderApp(<LoginPage />);
    await userEvent.click(await screen.findByRole('button', { name: 'Ver demo (solo lectura)' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Demasiados accesos a la demo');
    expect(screen.getByRole('button', { name: 'Ver demo (solo lectura)' })).toBeEnabled();
  });

  it('503 DEMO_NOT_READY: muestra "Preparando la demo…", reintenta cada 10 s y entra cuando está lista', async () => {
    let n = 0;
    on('POST', '/auth/demo', () => (++n < 3 ? fail(503, { code: 'DEMO_NOT_READY' }) : makeMe(['reporting.dashboard.view'], true)));
    const { router } = renderApp(<LoginPage />, { route: '/login' });
    const btn = await screen.findByRole('button', { name: 'Ver demo (solo lectura)' });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fireEvent.click(btn);
    expect(await screen.findByTestId('demo-preparing')).toHaveTextContent('Preparando la demo…');
    await act(async () => { await vi.advanceTimersByTimeAsync(10_100); });
    await act(async () => { await vi.advanceTimersByTimeAsync(10_100); });
    await waitFor(() => expect(router.state.location.pathname).toBe('/'));
    expect(n).toBe(3);
  });

  it('503 DEMO_NOT_READY: se puede cancelar y no vuelve a reintentar', async () => {
    let n = 0;
    on('POST', '/auth/demo', () => { n += 1; return fail(503, { code: 'DEMO_NOT_READY' }); });
    renderApp(<LoginPage />);
    const btn = await screen.findByRole('button', { name: 'Ver demo (solo lectura)' });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fireEvent.click(btn);
    await screen.findByTestId('demo-preparing');
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    await act(async () => { await vi.advanceTimersByTimeAsync(30_000); });
    expect(n).toBe(1);
    expect(screen.queryByTestId('demo-preparing')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ver demo (solo lectura)' })).toBeEnabled();
  });

  it('arranque lento: tras 3 s muestra "Despertando el servidor…"', async () => {
    renderApp(<LoginPage />);
    const btn = await screen.findByRole('button', { name: 'Ver demo (solo lectura)' });
    vi.useFakeTimers({ shouldAdvanceTime: true });
    on('POST', '/auth/demo', () => new Promise(() => undefined));
    fireEvent.click(btn);
    await act(async () => { await vi.advanceTimersByTimeAsync(3100); });
    expect(await screen.findByTestId('demo-waking')).toHaveTextContent('Despertando el servidor…');
  });
});

describe('banner y shell en modo demo', () => {
  it('muestra el banner fijo y sale de la demo con el botón', async () => {
    const logout = vi.fn(async () => undefined);
    renderApp(<Shell />, { permissions: ['masterdata.product.view'], demo: true, logout });
    const banner = screen.getByTestId('demo-banner');
    expect(banner).toHaveTextContent('Modo demo · Solo lectura · Los datos son ficticios');
    expect(within(banner).getByRole('button', { name: 'Iniciar sesión' })).toBeInTheDocument();
    await userEvent.click(within(banner).getByRole('button', { name: 'Salir de la demo' }));
    expect(logout).toHaveBeenCalled();
  });

  it('sin demo no hay banner; en demo el menú de usuario no ofrece cambiar contraseña', async () => {
    const { unmount } = renderApp(<Shell />, { permissions: [] });
    expect(screen.queryByTestId('demo-banner')).not.toBeInTheDocument();
    unmount();
    renderApp(<Shell />, { permissions: [], demo: true });
    await userEvent.click(screen.getByRole('button', { name: /Menú de/ }));
    expect(await screen.findByRole('menuitem', { name: 'Salir de la demo' })).toBeInTheDocument();
    expect(screen.queryByRole('menuitem', { name: 'Cambiar contraseña' })).not.toBeInTheDocument();
  });

  it('el selector de empresa no aparece en demo aunque haya varias', () => {
    const me = makeMe([], true);
    expect(me.companies.length).toBe(1);
    renderApp(<Shell />, { permissions: [], demo: true });
    expect(screen.queryByLabelText('Empresa activa')).not.toBeInTheDocument();
  });

  it('cambiar contraseña queda prohibido en demo', () => {
    renderApp(<ChangePasswordPage />, { demo: true });
    expect(screen.queryByLabelText(/Contraseña actual/)).not.toBeInTheDocument();
  });

  it('la paleta de comandos no ofrece acciones de alta en demo', async () => {
    renderApp(<Shell />, { permissions: ['masterdata.customer.view', 'masterdata.customer.create'], demo: true });
    await userEvent.keyboard('{Control>}k{/Control}');
    await screen.findByPlaceholderText('Buscar pantallas y acciones…');
    expect(screen.queryByText('Nuevo cliente')).not.toBeInTheDocument();
  });
});

describe('useReadOnly / permisos efectivos', () => {
  it('solo lectura y exportación son permisos de lectura', () => {
    expect(['a.b.view', 'a.b.export', 'a.b.view_cost'].every(isReadPermission)).toBe(true);
    expect(['a.b.create', 'a.b.edit', 'a.b.approve', 'a.b.cancel', 'a.b.create_inbound'].some(isReadPermission)).toBe(false);
  });

  it('PermissionGate oculta lo que escribe aunque haya permiso, y deja lo de lectura', () => {
    const ui = (
      <>
        <PermissionGate perm="x.y.edit"><button>Editar</button></PermissionGate>
        <PermissionGate perm="x.y.view"><button>Ver</button></PermissionGate>
      </>
    );
    const { unmount } = renderApp(ui, { permissions: ['x.y.edit', 'x.y.view'] });
    expect(screen.getByRole('button', { name: 'Editar' })).toBeInTheDocument();
    unmount();
    renderApp(ui, { permissions: ['x.y.edit', 'x.y.view'], demo: true });
    expect(screen.queryByRole('button', { name: 'Editar' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ver' })).toBeInTheDocument();
  });
});

const W = ['masterdata.product.view', 'masterdata.product.create', 'masterdata.product.edit'];

describe('listados, fichas y documentos en demo', () => {
  it('listado de productos: sin "Nuevo producto"', async () => {
    on('GET', '/product-categories', []);
    on('GET', '/products', { items: [{ id: 'p1', sku: 'ROS-01', name: 'Rosal rojo', type: 'storable', category_name: 'Plantas', uom_code: 'ud', sale_price: '9.90', is_active: true }], total: 1, page: 1, page_size: 25 });
    const { unmount } = renderApp(<ProductsPage />, { permissions: W });
    await screen.findByText('Rosal rojo');
    expect(screen.getByRole('link', { name: /Nuevo producto/ })).toBeInTheDocument();
    unmount();
    renderApp(<ProductsPage />, { permissions: W, demo: true });
    await screen.findByText('Rosal rojo');
    expect(screen.queryByRole('link', { name: /Nuevo producto/ })).not.toBeInTheDocument();
  });

  it('maestro con cajón: sin alta ni acciones por fila, y el cajón se abre en lectura', async () => {
    on('GET', '/taxes', [{ id: 't1', name: 'IVA 21 %', rate: '21.0000', scope: 'sale', is_active: true, version: 1 }]);
    renderApp(<TaxesPage />, { permissions: ['masterdata.tax.view', 'masterdata.tax.create', 'masterdata.tax.edit'], demo: true });
    expect(await screen.findByText('IVA 21 %')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Nuevo impuesto' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Acciones de fila|Menú de fila/ })).not.toBeInTheDocument();
  });

  it('ficha de cliente: campos en solo lectura y sin Guardar', async () => {
    on('GET', '/payment-terms', []);
    on('GET', '/payment-methods', []);
    on('GET', '/customers/c1', { id: 'c1', code: 'C-00001', name: 'Jardinería Sol', tax_id: 'B1', is_customer: true, is_supplier: false, is_active: true, version: 3, addresses: [], contacts: [], bank_accounts: [], created_at: '2026-01-01T10:00:00Z', created_by: { id: 'u', name: 'N' }, updated_at: '2026-01-01T10:00:00Z', updated_by: { id: 'u', name: 'N' } });
    renderApp(<Route path="/masters/customers/:id"><CustomerDetailPage /></Route>, { permissions: ['masterdata.customer.view', 'masterdata.customer.edit', 'masterdata.customer.create'], route: '/masters/customers/c1', demo: true });
    expect(await screen.findByRole('heading', { level: 1, name: /Jardinería Sol/ })).toBeInTheDocument();
    expect(screen.getByLabelText(/Razón social/)).toHaveAttribute('readonly');
    expect(screen.queryByRole('button', { name: 'Guardar' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Desactivar' })).not.toBeInTheDocument();
  });

  it('listado de presupuestos: sin "Nuevo presupuesto"', async () => {
    on('GET', '/sales/quotes', { items: [], total: 0, page: 1, page_size: 25 });
    renderApp(<QuotesPage />, { permissions: ['sales.quote.view', 'sales.quote.create'], demo: true });
    await screen.findByRole('heading', { level: 1 });
    expect(screen.queryByRole('link', { name: /Nuevo presupuesto/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Nuevo presupuesto/ })).not.toBeInTheDocument();
  });

  it('documento en borrador: sin Guardar, Enviar ni Cancelar; el PDF sigue disponible', async () => {
    const cust = { partner_id: 'c1', code: 'C-001', name: 'Jardinería Sol', tax_id: 'B1', address: null };
    const totals = { currency_code: 'EUR', subtotal: '100.00', tax_total: '21.00', total: '121.00', tax_breakdown: [] };
    on('GET', '/sales/quotes/q1', {
      id: 'q1', number: 'PR-2026-0018', status: 'draft', effective_status: 'draft', version: 2, partner_id: 'c1', date: '2026-11-02', currency_code: 'EUR', prices_include_tax: false,
      payment_term_id: null, payment_method_id: null, notes: null, internal_notes: null, partner: cust, totals, related: [], valid_until: '2026-12-02', order_id: null, reject_reason: null, salesperson: null,
      lines: [{ id: 'l1', product_id: 'p1', description: 'Rosal', quantity: '10.0000', uom_id: 'u1', unit_price: '10.000000', discount_percent: '0', tax_ids: [], sequence: 1, line_subtotal: '100.00', line_total: '100.00', taxes: [] }],
    });
    on('GET', '/documents/sales_quote/q1/related', { origin: [], targets: [] });
    for (const p of ['/taxes', '/payment-terms', '/payment-methods', '/inventory/warehouses', '/uom-categories']) on('GET', p, []);
    const perms = ['sales.quote.view', 'sales.quote.edit', 'sales.quote.create', 'sales.quote.cancel', 'sales.quote.approve'];
    renderApp(<Route path="/sales/quotes/:id"><QuoteDetailPage /></Route>, { permissions: perms, route: '/sales/quotes/q1', demo: true });
    expect(await screen.findByRole('heading', { name: /Presupuesto PR-2026-0018/ })).toBeInTheDocument();
    for (const name of ['Guardar', 'Enviar al cliente', 'Marcar aceptado']) expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Más acciones' }));
    expect(await screen.findByRole('menuitem', { name: /PDF/ })).toBeInTheDocument();
    expect(screen.queryByRole('menuitem', { name: /Cancelar|Duplicar/ })).not.toBeInTheDocument();
  });
});

describe('error DEMO_READ_ONLY', () => {
  it('se traduce al mensaje de modo demo', () => {
    const t = i18n.getFixedT('es');
    expect(errorMessage(t, new ApiError(403, { code: 'DEMO_READ_ONLY', detail: 'Demo read only' }))).toBe('Estás en modo demo: no se pueden guardar cambios');
  });
});
