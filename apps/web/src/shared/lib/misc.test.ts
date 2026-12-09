import { describe, expect, it, vi } from 'vitest';
import { formatCountdown, idleExpiryMs, remainingSeconds, safeNext } from './session';
import { formatIban, isValidIban } from './iban';
import { runBatch } from './batch';
import { localPage } from './localList';
import { checkPassword, isPasswordAcceptable } from '@/modules/auth/passwordRules';

describe('sesión por inactividad', () => {
  it('toma el mayor entre idle_expires_at y la última actividad + timeout', () => {
    const base = Date.parse('2026-01-01T10:00:00Z');
    expect(idleExpiryMs({ idleExpiresAt: '2026-01-01T10:30:00Z', idleTimeoutMinutes: 30, lastActivityMs: base })).toBe(base + 30 * 60_000);
    expect(idleExpiryMs({ idleExpiresAt: '2026-01-01T10:30:00Z', idleTimeoutMinutes: 30, lastActivityMs: base - 600_000 })).toBe(Date.parse('2026-01-01T10:30:00Z'));
  });
  it('cuenta atrás', () => {
    expect(remainingSeconds(10_000, 4_500)).toBe(6);
    expect(remainingSeconds(1_000, 5_000)).toBe(0);
    expect(formatCountdown(125)).toBe('2:05');
  });
  it('safeNext solo admite rutas internas', () => {
    expect(safeNext('/masters/products?q=a')).toBe('/masters/products?q=a');
    expect(safeNext('https://evil.test')).toBe('/');
    expect(safeNext('//evil.test')).toBe('/');
    expect(safeNext(null)).toBe('/');
  });
});

describe('IBAN', () => {
  it('valida con mod-97', () => {
    expect(isValidIban('ES91 2100 0418 4502 0005 1332')).toBe(true);
    expect(isValidIban('ES91 2100 0418 4502 0005 1333')).toBe(false);
    expect(isValidIban('xx')).toBe(false);
  });
  it('formatea en grupos de 4', () => {
    expect(formatIban('es9121000418450200051332')).toBe('ES91 2100 0418 4502 0005 1332');
  });
});

describe('runBatch', () => {
  it('ejecuta en secuencia, informa progreso y recoge errores sin abortar', async () => {
    const progress = vi.fn();
    const res = await runBatch([1, 2, 3], async (n) => { if (n === 2) throw new Error('x'); }, progress);
    expect(res.ok).toEqual([1, 3]);
    expect(res.failed.map((f) => f.item)).toEqual([2]);
    expect(progress).toHaveBeenLastCalledWith(3, 3);
  });
});

describe('localPage', () => {
  const rows = [{ n: 'Beta', v: 2 }, { n: 'álamo', v: 3 }, { n: 'Alfa', v: 1 }];
  const cfg = { searchText: (r: { n: string }) => r.n, sorters: { n: (r: { n: string }) => r.n, v: (r: { v: number }) => r.v } };
  const base = { page: 1, page_size: 25, filters: {} };
  it('busca sin acentos ni mayúsculas', () => {
    expect(localPage(rows, { ...base, q: 'ALAMO' }, cfg).items).toHaveLength(1);
  });
  it('ordena ascendente y descendente', () => {
    expect(localPage(rows, { ...base, sort: 'v' }, cfg).items.map((r) => r.v)).toEqual([1, 2, 3]);
    expect(localPage(rows, { ...base, sort: '-v' }, cfg).items.map((r) => r.v)).toEqual([3, 2, 1]);
  });
  it('pagina y devuelve el total', () => {
    const p = localPage(rows, { page: 2, page_size: 2, filters: {} }, cfg);
    expect(p.items).toHaveLength(1);
    expect(p.total).toBe(3);
  });
  it('aplica filtros', () => {
    expect(localPage(rows, { ...base, filters: { min: '2' } }, { filters: { min: (r: { v: number }, v: string) => r.v >= Number(v) } }).total).toBe(2);
  });
});

describe('requisitos de contraseña', () => {
  it('exige 10 caracteres', () => {
    expect(isPasswordAcceptable('corta1')).toBe(false);
    expect(isPasswordAcceptable('una-larga-1234')).toBe(true);
    expect(checkPassword('abc').hasDigit).toBe(false);
  });
});
