import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, apiFetch, buildQuery, setUnauthorizedHandler } from './http';

const json = (body: unknown, init: ResponseInit = {}) =>
  new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' }, ...init });

describe('apiFetch', () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock);
    document.cookie = 'erp_csrf=tok123';
  });
  afterEach(() => {
    fetchMock.mockReset();
    vi.unstubAllGlobals();
    setUnauthorizedHandler(null);
    document.cookie = 'erp_csrf=; max-age=0';
  });

  it('envía cookies y, en métodos que mutan, la cabecera CSRF', async () => {
    fetchMock.mockResolvedValue(json({ ok: true }));
    await apiFetch('/users', { method: 'POST', body: { a: 1 } });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe('/api/v1/users');
    expect(init.credentials).toBe('include');
    expect((init.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok123');
    expect(init.body).toBe('{"a":1}');
  });

  it('no envía CSRF en GET', async () => {
    fetchMock.mockResolvedValue(json({}));
    await apiFetch('/users');
    expect((fetchMock.mock.calls[0]?.[1] as RequestInit).headers).not.toHaveProperty('X-CSRF-Token');
  });

  it('serializa filtros y omite vacíos', () => {
    expect(buildQuery({ page: 2, q: '', a: ['x', 'y'], b: undefined, c: false })).toBe('?page=2&a=x&a=y&c=false');
  });

  it('convierte Problem Details en ApiError con errores por campo', async () => {
    fetchMock.mockResolvedValue(
      json({ code: 'VALIDATION_ERROR', detail: 'Hay 1 error', request_id: 'R1', errors: [{ field: 'name', code: 'REQUIRED' }] }, { status: 422, headers: { 'Content-Type': 'application/problem+json' } }),
    );
    const err = await apiFetch('/x').catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    const e = err as ApiError;
    expect(e.status).toBe(422);
    expect(e.requestId).toBe('R1');
    expect(e.errors[0]?.field).toBe('name');
  });

  it('lee Retry-After en 429', async () => {
    fetchMock.mockResolvedValue(json({ code: 'ACCOUNT_LOCKED' }, { status: 429, headers: { 'Retry-After': '840' } }));
    const e = (await apiFetch('/auth/login', { method: 'POST' }).catch((x: unknown) => x)) as ApiError;
    expect(e.code).toBe('ACCOUNT_LOCKED');
    expect(e.retryAfter).toBe(840);
  });

  it('un 401 llama al manejador de sesión caducada, salvo en el login', async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    fetchMock.mockResolvedValue(json({ code: 'SESSION_EXPIRED' }, { status: 401 }));
    await apiFetch('/users').catch(() => undefined);
    expect(handler).toHaveBeenCalledTimes(1);
    await apiFetch('/auth/login', { method: 'POST' }).catch(() => undefined);
    expect(handler).toHaveBeenCalledTimes(1);
  });

  it('un fallo de red es un ApiError NETWORK_ERROR', async () => {
    fetchMock.mockRejectedValue(new TypeError('failed'));
    const e = (await apiFetch('/x').catch((x: unknown) => x)) as ApiError;
    expect(e.code).toBe('NETWORK_ERROR');
  });

  it('204 devuelve undefined', async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    await expect(apiFetch('/x', { method: 'DELETE' })).resolves.toBeUndefined();
  });
});
