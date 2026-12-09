import { Text } from '@mantine/core';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { isNegative } from '@/shared/lib/money';

/** Importe de solo lectura con formato de empresa. Negativos con signo y color (nunca solo color). */
export function Money({ value, currency, decimals = 2 }: { value: string; currency?: string; decimals?: number }) {
  const f = useCompanyFormat();
  const neg = isNegative(value);
  return (
    <Text component="span" className="erp-num" c={neg ? 'var(--erp-danger-fg)' : undefined} style={{ textAlign: 'right' }}>
      {f.money(value, decimals)} {currency ?? f.currency}
    </Text>
  );
}

export function Qty({ value, uom, decimals = 2, fixed = false }: { value: string; uom?: string; decimals?: number; fixed?: boolean }) {
  const f = useCompanyFormat();
  return (
    <Text component="span" className="erp-num" style={{ textAlign: 'right' }}>
      {fixed ? f.money(value, decimals) : f.qty(value, decimals)}
      {uom ? ` ${uom}` : ''}
    </Text>
  );
}

export function DateText({ value, withTime = false }: { value: string | null | undefined; withTime?: boolean }) {
  const f = useCompanyFormat();
  return <>{withTime ? f.dateTime(value) : f.date(value)}</>;
}
