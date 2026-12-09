/**
 * Cálculo de líneas y totales de documentos comerciales (vista previa en cliente).
 * Reproduce la regla de docs/02-arquitectura.md §8.5 y docs/07-diseno-ui.md §5.6; el total oficial lo calcula el servidor.
 * Todo con big.js sobre cadenas decimales (nunca number). Genérico: sirve para compras y, en la Fase C, ventas.
 */
import Big from 'big.js';
import '@/shared/lib/money'; // fija el redondeo half-up de big.js

export interface TaxRef {
  id: string;
  name: string;
  /** Tasa en % (puede ser negativa: retención). */
  rate: string;
}

export interface CalcLine {
  quantity: string;
  unit_price: string;
  discount_percent: string;
  taxes: readonly TaxRef[];
}

export interface TaxBreakdownRow {
  tax_id: string;
  name: string;
  rate: string;
  base: string;
  amount: string;
}

export interface DocTotals {
  /** Importe de cada línea (base tras descuento; con impuestos incluidos si el precio los incluye). */
  lineAmounts: string[];
  /** Suma de bases imponibles (sin impuestos). */
  subtotal: string;
  tax_total: string;
  total: string;
  tax_breakdown: TaxBreakdownRow[];
}

const num = (v: string): Big => {
  try {
    return v === '' ? new Big(0) : new Big(v);
  } catch {
    return new Big(0);
  }
};

/** cantidad × precio × (1 − dto/100), redondeado a los decimales de la moneda. */
export function lineAmount(l: Pick<CalcLine, 'quantity' | 'unit_price' | 'discount_percent'>, decimals: number): string {
  return num(l.quantity).times(num(l.unit_price)).times(new Big(1).minus(num(l.discount_percent).div(100))).round(decimals).toFixed(decimals);
}

export function computeTotals(lines: readonly CalcLine[], opts: { pricesIncludeTax: boolean; decimals?: number }): DocTotals {
  const dec = opts.decimals ?? 2;
  const amounts = lines.map((l) => num(lineAmount(l, dec)));
  const rows = new Map<string, { tax: TaxRef; base: Big; amount: Big }>();
  const addRow = (tax: TaxRef, base: Big, amount: Big) => {
    const cur = rows.get(tax.id);
    if (cur) {
      cur.base = cur.base.plus(base);
      cur.amount = cur.amount.plus(amount);
    } else rows.set(tax.id, { tax, base, amount });
  };

  let subtotal = new Big(0);
  let total = new Big(0);

  if (!opts.pricesIncludeTax) {
    // Por impuesto: base = Σ importes de las líneas que lo llevan; cuota = round(base × tasa).
    const perTax = new Map<string, { tax: TaxRef; base: Big }>();
    lines.forEach((l, i) => {
      const a = amounts[i] ?? new Big(0);
      subtotal = subtotal.plus(a);
      for (const t of l.taxes) {
        const cur = perTax.get(t.id);
        if (cur) cur.base = cur.base.plus(a);
        else perTax.set(t.id, { tax: t, base: a });
      }
    });
    for (const { tax, base } of perTax.values()) addRow(tax, base, base.times(num(tax.rate)).div(100).round(dec));
    const taxTotal = [...rows.values()].reduce((s, r) => s.plus(r.amount), new Big(0));
    total = subtotal.plus(taxTotal);
  } else {
    // Por combinación de impuestos: G = Σ importes; base = round(G / (1 + Σtasas/100)); cuotas = G − base repartidas por tasa.
    const groups = new Map<string, { taxes: readonly TaxRef[]; g: Big }>();
    lines.forEach((l, i) => {
      const key = l.taxes.map((t) => t.id).sort().join('+');
      const cur = groups.get(key);
      const a = amounts[i] ?? new Big(0);
      if (cur) cur.g = cur.g.plus(a);
      else groups.set(key, { taxes: l.taxes, g: a });
    });
    for (const { taxes, g } of groups.values()) {
      total = total.plus(g);
      const sumRates = taxes.reduce((s, t) => s.plus(num(t.rate)), new Big(0));
      const base = sumRates.eq(0) ? g : g.div(new Big(1).plus(sumRates.div(100))).round(dec);
      subtotal = subtotal.plus(base);
      const quota = g.minus(base);
      let rest = quota;
      taxes.forEach((t, idx) => {
        const last = idx === taxes.length - 1;
        const part = last ? rest : sumRates.eq(0) ? new Big(0) : quota.times(num(t.rate)).div(sumRates).round(dec);
        rest = rest.minus(part);
        addRow(t, base, part);
      });
    }
  }

  const breakdown: TaxBreakdownRow[] = [...rows.values()].map(({ tax, base, amount }) => ({
    tax_id: tax.id, name: tax.name, rate: tax.rate, base: base.toFixed(dec), amount: amount.toFixed(dec),
  }));
  const taxTotal = breakdown.reduce((s, r) => s.plus(r.amount), new Big(0));
  return {
    lineAmounts: amounts.map((a) => a.toFixed(dec)),
    subtotal: subtotal.toFixed(dec),
    tax_total: taxTotal.toFixed(dec),
    total: total.toFixed(dec),
    tax_breakdown: breakdown,
  };
}
