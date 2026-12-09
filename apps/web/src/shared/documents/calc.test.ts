import { describe, expect, it } from 'vitest';
import { computeTotals, lineAmount, type CalcLine, type TaxRef } from './calc';

const iva21: TaxRef = { id: 'iva21', name: 'IVA 21 %', rate: '21' };
const iva4: TaxRef = { id: 'iva4', name: 'IVA 4 %', rate: '4' };
const re: TaxRef = { id: 're', name: 'Recargo 5,2 %', rate: '5.2' };
const ret: TaxRef = { id: 'ret', name: 'Retención 15 %', rate: '-15' };

// Ejemplo verificado de docs/07 §5.6
const EXAMPLE: CalcLine[] = [
  { quantity: '10', unit_price: '24.50', discount_percent: '10', taxes: [iva21] },
  { quantity: '2', unit_price: '89.90', discount_percent: '0', taxes: [iva21] },
  { quantity: '5', unit_price: '12.00', discount_percent: '0', taxes: [iva4] },
];

describe('computeTotals', () => {
  it('importes de línea del ejemplo: 220,50 · 179,80 · 60,00', () => {
    expect(computeTotals(EXAMPLE, { pricesIncludeTax: false }).lineAmounts).toEqual(['220.50', '179.80', '60.00']);
  });

  it('precios sin impuestos: total 546,76 con desglose IVA 21 % (84,06) e IVA 4 % (2,40)', () => {
    const t = computeTotals(EXAMPLE, { pricesIncludeTax: false });
    expect(t.subtotal).toBe('460.30');
    expect(t.tax_total).toBe('86.46');
    expect(t.total).toBe('546.76');
    expect(t.tax_breakdown).toEqual([
      { tax_id: 'iva21', name: 'IVA 21 %', rate: '21', base: '400.30', amount: '84.06' },
      { tax_id: 'iva4', name: 'IVA 4 %', rate: '4', base: '60.00', amount: '2.40' },
    ]);
  });

  it('precios con impuestos incluidos: total 460,30 (suma exacta de lo introducido)', () => {
    const t = computeTotals(EXAMPLE, { pricesIncludeTax: true });
    expect(t.total).toBe('460.30');
    expect(t.tax_breakdown).toEqual([
      { tax_id: 'iva21', name: 'IVA 21 %', rate: '21', base: '330.83', amount: '69.47' },
      { tax_id: 'iva4', name: 'IVA 4 %', rate: '4', base: '57.69', amount: '2.31' },
    ]);
    expect(t.subtotal).toBe('388.52');
    expect(t.tax_total).toBe('71.78');
  });

  it('documento vacío: todo a cero', () => {
    const t = computeTotals([], { pricesIncludeTax: false });
    expect(t).toMatchObject({ subtotal: '0.00', tax_total: '0.00', total: '0.00', tax_breakdown: [] });
  });

  it('varios impuestos por línea: IVA + recargo (sin IVA incluido)', () => {
    const t = computeTotals([{ quantity: '1', unit_price: '100', discount_percent: '0', taxes: [iva21, re] }], { pricesIncludeTax: false });
    expect(t.tax_total).toBe('26.20');
    expect(t.total).toBe('126.20');
  });

  it('con impuestos incluidos y varios impuestos: el último absorbe el resto', () => {
    const t = computeTotals([{ quantity: '1', unit_price: '126.20', discount_percent: '0', taxes: [iva21, re] }], { pricesIncludeTax: true });
    expect(t.total).toBe('126.20');
    expect(t.subtotal).toBe('100.00');
    expect(t.tax_breakdown.map((r) => r.amount)).toEqual(['21.00', '5.20']);
  });

  it('retención negativa: resta del total', () => {
    const t = computeTotals([{ quantity: '1', unit_price: '1000', discount_percent: '0', taxes: [iva21, ret] }], { pricesIncludeTax: false });
    expect(t.tax_breakdown.find((r) => r.tax_id === 'ret')?.amount).toBe('-150.00');
    expect(t.total).toBe('1060.00');
  });

  it('línea sin impuestos y valores vacíos o inválidos no rompen el cálculo', () => {
    const t = computeTotals([{ quantity: '', unit_price: 'x', discount_percent: '', taxes: [] }], { pricesIncludeTax: true });
    expect(t.total).toBe('0.00');
  });

  it('redondeo half-up al céntimo', () => {
    expect(lineAmount({ quantity: '3', unit_price: '0.335', discount_percent: '0' }, 2)).toBe('1.01');
    expect(lineAmount({ quantity: '1', unit_price: '2.675', discount_percent: '0' }, 2)).toBe('2.68');
  });
});
