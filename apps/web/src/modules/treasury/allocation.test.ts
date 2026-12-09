import { describe, expect, it } from 'vitest';
import type { OpenItem } from '@/api/manual/types';
import { autoAllocate, sumAllocation } from './allocation';

const item = (id: string, due: string, residual: string): OpenItem => ({
  document: { type: 'supplier_invoice', id, number: id, status: 'confirmed', date: due }, due_date: due, total: residual, residual,
});

describe('autoAllocate', () => {
  const items = [item('b', '2026-12-10', '100.00'), item('a', '2026-11-01', '50.00'), item('c', '2027-01-10', '80.00')];
  it('asigna a la más antigua primero y no supera el pendiente', () => {
    expect(autoAllocate(items, '120')).toEqual({ a: '50', b: '70' });
  });
  it('un importe mayor que el total pendiente deja el resto sin asignar', () => {
    expect(sumAllocation(autoAllocate(items, '1000'))).toBe('230');
  });
  it('importe cero o vacío no asigna nada', () => {
    expect(autoAllocate(items, '')).toEqual({});
  });
});
