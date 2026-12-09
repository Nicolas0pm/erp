import Big from 'big.js';
import type { OpenItem } from '@/api/manual/types';
import '@/shared/lib/money';

/** Reparte `amount` entre las partidas abiertas, de la más antigua (vencimiento) a la más reciente, sin pasar del pendiente. */
export function autoAllocate(items: readonly OpenItem[], amount: string): Record<string, string> {
  let rest = new Big(amount || '0');
  const out: Record<string, string> = {};
  const sorted = [...items].sort((a, b) => a.due_date.localeCompare(b.due_date));
  for (const it of sorted) {
    if (rest.lte(0)) break;
    const take = rest.gt(it.residual) ? new Big(it.residual) : rest;
    out[it.document.id] = take.toString();
    rest = rest.minus(take);
  }
  return out;
}

export function sumAllocation(alloc: Record<string, string>): string {
  return Object.values(alloc).reduce((s, v) => s.plus(v || '0'), new Big(0)).toString();
}
