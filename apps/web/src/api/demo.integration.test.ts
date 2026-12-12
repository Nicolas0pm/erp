/**
 * Sesión demo contra la API REAL (no se ejecuta por defecto).
 *   API_INTEGRATION=1 API_URL=http://localhost:8000/api/v1 npx vitest run src/api/demo.integration.test.ts
 * Requiere la API con DEMO_ENABLED=true y la empresa demo sembrada. No usa credenciales.
 */
import { beforeAll, describe, expect, it, vi } from 'vitest';

const RUN = process.env.API_INTEGRATION === '1';
const API = process.env.API_URL ?? 'http://localhost:8000/api/v1';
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
      if (/max-age=0/i.test(line) || value === '') jar.delete(name);
      else jar.set(name, value);
      if (name === 'erp_csrf') document.cookie = value ? `erp_csrf=${value}` : 'erp_csrf=; max-age=0';
    }
    return res;
  }) as typeof fetch;
}

const params = (page_size = 5) => ({ page: 1, page_size, filters: {} });

describe.skipIf(!RUN)('API real: sesión demo de solo lectura', () => {
  let api: typeof import('./endpoints');
  let http: typeof import('./http');
  let docs: typeof import('./docs');
  let sales: typeof import('./sales');

  beforeAll(async () => {
    vi.stubEnv('VITE_API_URL', API);
    installFetch();
    http = await import('./http');
    api = await import('./endpoints');
    docs = await import('./docs');
    sales = await import('./sales');
  });

  it('POST /auth/demo abre sesión con is_demo, permisos solo de lectura y sin core.user/role/audit', async () => {
    const me = await api.authApi.demo();
    expect(me.is_demo).toBe(true);
    expect(me.active_company?.name).toMatch(/Vivero/);
    expect(http.readCsrfToken()).toBeTruthy();
    expect(me.permissions.length).toBeGreaterThan(5);
    expect(me.permissions.filter((p) => !/\.(view|view_cost|export)$/.test(p))).toEqual([]);
    expect(me.permissions.filter((p) => /^core\.(user|role|audit)\./.test(p))).toEqual([]);
    expect((await api.authApi.me()).is_demo).toBe(true);
  });

  it('dashboard con datos', async () => {
    const d = await sales.reportingApi.dashboard();
    expect(JSON.stringify(d).length).toBeGreaterThan(50);
    expect(d.kpis.length).toBeGreaterThan(0);
  });

  it('listados de facturas, productos y stock con datos', async () => {
    const inv = await sales.salesInvoicesApi.list(params());
    expect(inv.total).toBeGreaterThan(0);
    const prod = await api.productsApi.list(params());
    expect(prod.total).toBeGreaterThan(0);
    const stock = await docs.stockApi.list(params());
    expect(stock.total).toBeGreaterThan(0);
  });

  it('PDF de una factura confirmada responde 200 application/pdf', async () => {
    const list = await sales.salesInvoicesApi.list({ ...params(25), filters: { status: 'confirmed' } });
    const first = list.items[0];
    expect(first).toBeTruthy();
    const res = await fetch(sales.salesInvoicesApi.pdfUrl(first!.id), { credentials: 'include' });
    expect(res.status).toBe(200);
    expect(res.headers.get('content-type')).toMatch(/pdf/);
    expect((await res.arrayBuffer()).byteLength).toBeGreaterThan(500);
  });

  it('exportar CSV de productos está permitido', async () => {
    const res = await fetch(api.exportHref('/products'), { credentials: 'include' });
    expect(res.status).toBe(200);
  });

  it('escrituras (crear cliente, cambiar empresa, cambiar contraseña) dan 403 DEMO_READ_ONLY', async () => {
    const customers = api.partnersApi('customers');
    await expect(
      customers.create({ name: 'ZZ-TEST', addresses: [{ type: 'billing', is_default: true, street: 'C', city: 'M', postal_code: '1', country_code: 'ES' }], contacts: [] }),
    ).rejects.toMatchObject({ status: 403, code: 'DEMO_READ_ONLY' });
    const me = await api.authApi.me();
    await expect(api.authApi.switchCompany(me.active_company!.id)).rejects.toMatchObject({ status: 403, code: 'DEMO_READ_ONLY' });
    await expect(api.authApi.changePassword('x', 'Nueva-Clave-12345')).rejects.toMatchObject({ status: 403, code: 'DEMO_READ_ONLY' });
  });

  it('logout cierra la sesión demo', async () => {
    await api.authApi.logout();
    await expect(api.authApi.me()).rejects.toMatchObject({ status: 401 });
  });
});
