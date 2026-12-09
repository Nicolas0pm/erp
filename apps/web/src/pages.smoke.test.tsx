/**
 * Pruebas de humo: montan las pantallas reales con un `fetch` simulado y comprueban que
 * cargan, muestran los datos del contrato y respetan los permisos.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderApp } from '@/test-utils';
import { CustomersPage } from '@/modules/masterdata/PartnersPage';
import { CustomerDetailPage } from '@/modules/masterdata/PartnerDetailPage';
import { ProductsPage } from '@/modules/masterdata/ProductsPage';
import { TaxesPage } from '@/modules/masterdata/TaxesPage';
import { PaymentTermsPage } from '@/modules/masterdata/PaymentTermsPage';
import { RoleDetailPage } from '@/modules/settings/RoleDetailPage';
import { UsersPage } from '@/modules/settings/UsersPage';
import { UserDetailPage } from '@/modules/settings/UserDetailPage';
import { CompanyPage } from '@/modules/settings/CompanyPage';
import { DashboardPage } from '@/modules/dashboard/DashboardPage';
import { Route } from './test-route';

type Handler = (url: URL, init: RequestInit) => unknown;
const routes = new Map<string, Handler>();
const calls: { method: string; url: string; body: unknown }[] = [];

function on(method: string, path: string, h: Handler | unknown) {
  routes.set(`${method} ${path}`, typeof h === 'function' ? (h as Handler) : () => h);
}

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

const stamp = { created_at: '2026-01-01T10:00:00Z', created_by: { id: 'u', name: 'N' }, updated_at: '2026-01-01T10:00:00Z', updated_by: { id: 'u', name: 'N' } };

describe('pantallas de maestros', () => {
  it('listado de clientes: filas, paginación y acción de crear solo con permiso', async () => {
    on('GET', '/customers', { items: [{ id: 'c1', code: 'C-00001', name: 'Ferretería Ríos S.L.', tax_id: 'B12345678', city: 'Sevilla', email: 'a@r.es', phone: null, is_active: true }], total: 1, page: 1, page_size: 25 });
    const { unmount } = renderApp(<CustomersPage />, { permissions: ['masterdata.customer.view'] });
    expect(await screen.findByText('Ferretería Ríos S.L.')).toBeInTheDocument();
    expect(screen.getByText('Mostrando 1 a 1 de 1')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Nuevo cliente/ })).not.toBeInTheDocument();
    expect(calls[0]?.url).toContain('is_active=true');
    unmount();
    renderApp(<CustomersPage />, { permissions: ['masterdata.customer.view', 'masterdata.customer.create'] });
    expect(await screen.findByRole('link', { name: /Nuevo cliente/ })).toBeInTheDocument();
  });

  it('ficha de cliente nueva: valida y envía el payload según 03-api', async () => {
    on('GET', '/payment-terms', []);
    on('GET', '/payment-methods', []);
    on('POST', '/customers', (): unknown => ({ id: 'new', code: 'C-00002', is_customer: true, is_supplier: false, is_active: true, version: 1, name: 'X', addresses: [], contacts: [], bank_accounts: [], ...stamp }));
    renderApp(<Route path="/masters/customers/new"><CustomerDetailPage /></Route>, { permissions: ['masterdata.customer.create', 'masterdata.customer.view'], route: '/masters/customers/new' });
    await userEvent.type(await screen.findByLabelText(/Razón social/), 'Nuevo Cliente SL');
    await userEvent.click(screen.getByRole('tab', { name: /Direcciones/ }));
    await userEvent.type(screen.getByLabelText(/^Dirección \*/), 'C/ Mayor 5');
    await userEvent.type(screen.getAllByLabelText(/Código postal/)[0] as HTMLElement, '28001');
    await userEvent.type(screen.getAllByLabelText(/^Ciudad/)[0] as HTMLElement, 'Madrid');
    await userEvent.click(await screen.findByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'POST' && c.url === '/customers')).toBe(true));
    const post = calls.find((c) => c.method === 'POST')?.body as { name: string; addresses: { type: string; is_default: boolean; country_code: string }[]; customer_payment_term_id?: unknown };
    expect(post.name).toBe('Nuevo Cliente SL');
    expect(post.addresses[0]).toMatchObject({ type: 'billing', is_default: true, country_code: 'ES' });
  });

  it('ficha de cliente en solo lectura sin permiso de edición', async () => {
    on('GET', '/payment-terms', []);
    on('GET', '/payment-methods', []);
    on('GET', '/customers/c1', { id: 'c1', code: 'C-00001', name: 'Ferretería Ríos S.L.', tax_id: 'B1', is_customer: true, is_supplier: false, is_active: false, version: 3, addresses: [{ id: 'a1', type: 'billing', is_default: true, street: 'Calle', city: 'Sevilla', postal_code: '41001', country_code: 'ES' }], contacts: [], bank_accounts: [], ...stamp });
    renderApp(<Route path="/masters/customers/:id"><CustomerDetailPage /></Route>, { permissions: ['masterdata.customer.view'], route: '/masters/customers/c1' });
    expect(await screen.findByRole('heading', { level: 1, name: /Ferretería Ríos/ })).toBeInTheDocument();
    expect(screen.getByLabelText(/Razón social/)).toHaveAttribute('readonly');
    expect(screen.getByText(/Registro inactivo/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Reactivar' })).not.toBeInTheDocument();
  });

  it('listado de productos con importes formateados y filtro de activo por defecto', async () => {
    on('GET', '/product-categories', []);
    on('GET', '/products', { items: [{ id: 'p1', sku: 'TAL-18V', name: 'Taladro percutor 18V', type: 'storable', category_name: 'Herramientas', uom_code: 'ud', sale_price: '89.90', is_active: true }], total: 1, page: 1, page_size: 25 });
    renderApp(<ProductsPage />, { permissions: ['masterdata.product.view'] });
    await waitFor(() => expect(screen.getByText('Taladro percutor 18V')).toBeInTheDocument());
    expect(screen.getByText('89,90 EUR')).toBeInTheDocument();
    expect(screen.getByText('Almacenable')).toBeInTheDocument();
  });

  it('impuestos: listado local, cajón de alta y validación de tasa', async () => {
    on('GET', '/taxes', [{ id: 't1', name: 'IVA 21 %', code: 'IVA21', rate: '21.0000', scope: 'sale', is_active: true, version: 1 }]);
    on('POST', '/taxes', { id: 't2', name: 'x', code: 'x', rate: '4', scope: 'sale', is_active: true, version: 1 });
    renderApp(<TaxesPage />, { permissions: ['masterdata.tax.view', 'masterdata.tax.create', 'masterdata.tax.edit'] });
    expect(await screen.findByText('IVA 21 %')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Nuevo impuesto' }));
    const dlg = await screen.findByRole('dialog');
    await userEvent.type(within(dlg).getByLabelText(/Nombre/), 'IVA 4 %');
    await userEvent.type(within(dlg).getByLabelText(/Código/), 'IVA4');
    await userEvent.type(within(dlg).getByLabelText(/Tasa/), '400');
    await userEvent.click(within(dlg).getByRole('button', { name: 'Guardar' }));
    expect(await within(dlg).findAllByText(/Valor demasiado alto/)).not.toHaveLength(0);
    await userEvent.clear(within(dlg).getByLabelText(/Tasa/));
    await userEvent.type(within(dlg).getByLabelText(/Tasa/), '4');
    await userEvent.click(within(dlg).getByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({ name: 'IVA 4 %', code: 'IVA4', rate: '4.0000', scope: 'sale' }));
  });

  it('condiciones de pago: las líneas deben sumar 100', async () => {
    on('GET', '/payment-terms', [{ id: 'pt1', name: '30 días', lines: [{ percent: '100.00', days: 30, end_of_month: false }], version: 1 }]);
    on('GET', '/payment-methods', []);
    renderApp(<PaymentTermsPage />, { permissions: ['masterdata.payment_term.view', 'masterdata.payment_term.create', 'masterdata.payment_term.edit'] });
    expect(await screen.findByText('30 días')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Nueva condición' }));
    const dlg = await screen.findByRole('dialog');
    await userEvent.type(within(dlg).getByLabelText(/^Nombre/), '50/50');
    const pct = within(dlg).getByLabelText(/Porcentaje/);
    await userEvent.clear(pct);
    await userEvent.type(pct, '50');
    await userEvent.click(within(dlg).getByRole('button', { name: 'Guardar' }));
    expect((await within(dlg).findAllByText(/deben sumar 100/)).length).toBeGreaterThan(0);
  });
});

describe('pantallas de configuración', () => {
  const catalog = [
    { module: 'sales', resource: 'invoice', action: 'view', code: 'sales.invoice.view', label_key: '' },
    { module: 'sales', resource: 'invoice', action: 'approve', code: 'sales.invoice.approve', label_key: '' },
  ];
  it('rol de sistema: matriz en solo lectura y aviso', async () => {
    on('GET', '/permissions', catalog);
    on('GET', '/roles/r1', { id: 'r1', name: 'Ventas', description: null, is_system: true, permission_codes: ['sales.invoice.view'], user_count: 12, version: 1 });
    renderApp(<Route path="/settings/roles/:id"><RoleDetailPage /></Route>, { permissions: ['core.role.view', 'core.role.edit'], route: '/settings/roles/r1' });
    expect(await screen.findByText(/Los roles de sistema no se pueden modificar/)).toBeInTheDocument();
    const cb = await screen.findByRole('checkbox', { name: 'Facturas: Aprobar' });
    expect(cb).toBeDisabled();
    expect(screen.getByRole('checkbox', { name: 'Facturas: Ver' })).toBeChecked();
  });
  it('rol personalizado: conceder Aprobar concede Ver y guarda la lista completa con version', async () => {
    on('GET', '/permissions', catalog);
    on('GET', '/roles/r2', { id: 'r2', name: 'Custom', description: null, is_system: false, permission_codes: [], user_count: 0, version: 4 });
    on('PATCH', '/roles/r2', { id: 'r2', name: 'Custom', description: '', is_system: false, permission_codes: [], user_count: 0, version: 5 });
    on('GET', '/roles', []);
    renderApp(<Route path="/settings/roles/:id"><RoleDetailPage /></Route>, { permissions: ['core.role.view', 'core.role.edit'], route: '/settings/roles/r2' });
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Facturas: Aprobar' }));
    expect(screen.getByRole('checkbox', { name: 'Facturas: Ver' })).toBeChecked();
    await userEvent.click(await screen.findByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'PATCH')?.body).toMatchObject({ version: 4, permission_codes: expect.arrayContaining(['sales.invoice.view', 'sales.invoice.approve']) }));
  });

  it('usuarios: listado con estado y roles de la empresa activa', async () => {
    on('GET', '/users', { items: [{ id: 'u2', email: 'ana@e.es', name: 'Ana López', is_active: true, locked_until: null, last_login_at: '2026-12-07T17:40:00Z', assignments: [{ company_id: 'c1', company_name: 'Empresa Demo', roles: [{ id: 'r', name: 'Ventas' }], is_default: true }], version: 1 }], total: 1, page: 1, page_size: 25 });
    renderApp(<UsersPage />, { permissions: ['core.user.view'] });
    expect(await screen.findByText('Ana López')).toBeInTheDocument();
    expect(screen.getByText('Ventas')).toBeInTheDocument();
    expect(screen.getByText('Activo')).toBeInTheDocument();
  });

  it('usuario nuevo: pide correo y nombre y envía la asignación a la empresa activa', async () => {
    on('GET', '/roles', [{ id: 'r', name: 'Ventas', description: null, is_system: true, permission_codes: [], user_count: 1, version: 1 }]);
    on('POST', '/users', { id: 'u9', email: 'x@y.es', name: 'X', is_active: true, locked_until: null, last_login_at: null, assignments: [], version: 1 });
    renderApp(<Route path="/settings/users/new"><UserDetailPage /></Route>, { permissions: ['core.user.view', 'core.user.create', 'core.role.view', 'core.role.edit'], route: '/settings/users/new' });
    await userEvent.type(await screen.findByLabelText(/^Nombre/), 'Nuevo Usuario');
    await userEvent.type(screen.getByLabelText(/^Correo/), 'nuevo@e.es');
    await userEvent.click(await screen.findByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({ email: 'nuevo@e.es', name: 'Nuevo Usuario', assignments: [{ company_id: 'c1', role_ids: [], is_default: true }] }));
  });

  it('empresa: pestañas y datos de la empresa actual', async () => {
    on('GET', '/companies/current', { id: 'c1', legal_name: 'Distribuciones Norte S.L.', trade_name: null, tax_id: 'B11122233', address: { street: 'C/ Mayor 5', city: 'Madrid', postal_code: '28001', province: null, country_code: 'ES' }, base_currency: 'EUR', fiscal_year_start_month: 1, logo_url: null, version: 2 });
    on('GET', '/currencies', [{ code: 'EUR', name: 'Euro', symbol: '€', decimals: 2, enabled: true }]);
    renderApp(<CompanyPage />, { permissions: ['core.company.view', 'core.company.edit', 'masterdata.currency.view'] });
    expect(await screen.findByDisplayValue('Distribuciones Norte S.L.')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Ajustes' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Series de numeración' })).toBeInTheDocument();
  });

  it('dashboard sin KPIs permitidos muestra la bienvenida', () => {
    renderApp(<DashboardPage />);
    expect(screen.getByText('Bienvenido')).toBeInTheDocument();
  });
  it('dashboard con permisos muestra las tarjetas KPI', () => {
    renderApp(<DashboardPage />, { permissions: ['reporting.dashboard.view', 'sales.invoice.view'] });
    expect(screen.getByText('Ventas del mes')).toBeInTheDocument();
    expect(screen.getByText('Facturas vencidas')).toBeInTheDocument();
    expect(screen.queryByText('Pedidos pendientes')).not.toBeInTheDocument();
  });
});
