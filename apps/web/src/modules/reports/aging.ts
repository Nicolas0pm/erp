import Big from 'big.js';
import '@/shared/lib/money';

export type AgingBucket = 'current' | 'd1_30' | 'd31_60' | 'd61_90' | 'd90plus';
export const AGING_BUCKETS: AgingBucket[] = ['current', 'd1_30', 'd31_60', 'd61_90', 'd90plus'];

export interface AgingInput {
  partnerId: string;
  partnerName: string;
  due_date: string | null;
  residual: string;
}
export interface AgingRow {
  partnerId: string;
  partnerName: string;
  buckets: Record<AgingBucket, string>;
  total: string;
}
export interface AgingResult {
  rows: AgingRow[];
  totals: Record<AgingBucket, string>;
  total: string;
}

const DAY = 86_400_000;
const toDay = (iso: string) => Math.floor(Date.parse(`${iso}T00:00:00Z`) / DAY);

/** Tramo de antigüedad según los días de retraso del vencimiento a `today` (YYYY-MM-DD). Sin vencimiento: no vencido. */
export function bucketOf(dueDate: string | null, today: string): AgingBucket {
  if (!dueDate) return 'current';
  const late = toDay(today) - toDay(dueDate);
  if (late <= 0) return 'current';
  if (late <= 30) return 'd1_30';
  if (late <= 60) return 'd31_60';
  if (late <= 90) return 'd61_90';
  return 'd90plus';
}

const zero = (): Record<AgingBucket, Big> => ({ current: new Big(0), d1_30: new Big(0), d31_60: new Big(0), d61_90: new Big(0), d90plus: new Big(0) });
const str = (b: Record<AgingBucket, Big>): Record<AgingBucket, string> => ({
  current: b.current.toString(), d1_30: b.d1_30.toString(), d31_60: b.d31_60.toString(), d61_90: b.d61_90.toString(), d90plus: b.d90plus.toString(),
});

/** Antigüedad de saldos de cobros: pendiente por cliente y tramo de vencimiento; las filas salen por total descendente. */
export function computeAging(items: readonly AgingInput[], today: string): AgingResult {
  const byPartner = new Map<string, { name: string; b: Record<AgingBucket, Big> }>();
  const totals = zero();
  for (const it of items) {
    if (new Big(it.residual).eq(0)) continue;
    const cur = byPartner.get(it.partnerId) ?? { name: it.partnerName, b: zero() };
    const k = bucketOf(it.due_date, today);
    cur.b[k] = cur.b[k].plus(it.residual);
    totals[k] = totals[k].plus(it.residual);
    byPartner.set(it.partnerId, cur);
  }
  const rows: AgingRow[] = [...byPartner.entries()]
    .map(([partnerId, { name, b }]) => ({ partnerId, partnerName: name, buckets: str(b), total: AGING_BUCKETS.reduce((s, k) => s.plus(b[k]), new Big(0)).toString() }))
    .sort((a, b) => new Big(b.total).cmp(a.total));
  return { rows, totals: str(totals), total: AGING_BUCKETS.reduce((s, k) => s.plus(totals[k]), new Big(0)).toString() };
}
