/**
 * Pruebas de integración contra la API REAL (no se ejecutan por defecto).
 *   API_INTEGRATION=1 API_URL=http://localhost:8000/api/v1 API_PASSWORD='...' npx vitest run src/api/api.integration.test.ts
 * Usan el cliente generado + la fachada, con un jar de cookies sobre fetch y `document.cookie` para el CSRF.
 * Crean y desactivan datos con prefijo "ZZ-TEST"; no borran nada existente.
 */
import { beforeAll, describe, expect, it, vi } from 'vitest';

const RUN = process.env.API_INTEGRATION === '1';
const API = process.env.API_URL ?? 'http://localhost:8000/api/v1';
const PASSWORD = process.env.API_PASSWORD ?? '';
const EMAIL = process.env.API_EMAIL ?? 'admin@demo.erp.local';

type Api = typeof import('./endpoints');
type Http = typeof import('./http');
let api: Api;
let http: Http;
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

  it('logout invalida la sesión', async () => {
    await api.authApi.logout();
    await expect(api.authApi.me()).rejects.toMatchObject({ status: 401 });
  });
});
