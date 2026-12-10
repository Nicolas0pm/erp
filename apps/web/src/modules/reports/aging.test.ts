import { describe, expect, it } from 'vitest';
import { bucketOf, computeAging } from './aging';

describe('antigüedad de saldos', () => {
  it('asigna el tramo por días de retraso', () => {
    const today = '2026-12-10';
    expect(bucketOf('2026-12-10', today)).toBe('current');
    expect(bucketOf('2026-12-31', today)).toBe('current');
    expect(bucketOf(null, today)).toBe('current');
    expect(bucketOf('2026-12-09', today)).toBe('d1_30');
    expect(bucketOf('2026-11-10', today)).toBe('d1_30');
    expect(bucketOf('2026-11-09', today)).toBe('d31_60');
    expect(bucketOf('2026-10-10', today)).toBe('d61_90');
    expect(bucketOf('2026-06-01', today)).toBe('d90plus');
  });

  it('agrupa por cliente, suma por tramo, ignora saldos cero y ordena por total', () => {
    const r = computeAging([
      { partnerId: 'a', partnerName: 'A', due_date: '2026-12-20', residual: '100.00' },
      { partnerId: 'a', partnerName: 'A', due_date: '2026-11-01', residual: '50.50' },
      { partnerId: 'b', partnerName: 'B', due_date: '2026-01-01', residual: '700' },
      { partnerId: 'c', partnerName: 'C', due_date: '2026-01-01', residual: '0' },
    ], '2026-12-10');
    expect(r.rows.map((x) => x.partnerId)).toEqual(['b', 'a']);
    expect(r.rows[1]?.buckets).toMatchObject({ current: '100', d31_60: '50.5' });
    expect(r.totals).toMatchObject({ current: '100', d31_60: '50.5', d90plus: '700' });
    expect(r.total).toBe('850.5');
  });
});
