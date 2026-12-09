import { useEffect, useState } from 'react';
import { Divider, Paper, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import type { DocTotals } from './calc';

export interface TotalsPanelProps {
  totals: Pick<DocTotals, 'subtotal' | 'tax_total' | 'total' | 'tax_breakdown'>;
  currency: string;
  pricesIncludeTax: boolean;
  /** Vista previa en cliente (muestra la nota de que el oficial lo calcula el servidor). */
  preview?: boolean;
  decimals?: number;
}

/**
 * Totales e impuestos de un documento (genérico). Con precios sin impuestos: base, cuotas y total.
 * Con impuestos incluidos: total y "de los cuales IVA x %". Región aria-live (debounce 500 ms) con el total.
 */
export function TotalsPanel({ totals, currency, pricesIncludeTax, preview = false, decimals = 2 }: TotalsPanelProps) {
  const { t } = useTranslation('docs');
  const f = useCompanyFormat();
  const m = (v: string) => f.money(v, decimals);
  const [announced, setAnnounced] = useState(totals.total);
  useEffect(() => {
    const id = setTimeout(() => setAnnounced(totals.total), 500);
    return () => clearTimeout(id);
  }, [totals.total]);

  return (
    <Paper p="md" withBorder aria-label={t('totals.title')} component="section" maw={420} ml="auto">
      <Stack gap={4}>
        <Row label={pricesIncludeTax ? t('totals.baseIncl') : t('totals.base')} value={`${m(totals.subtotal)}`} />
        {totals.tax_breakdown.map((r) => (
          <Row
            key={r.tax_id}
            label={pricesIncludeTax ? t('totals.ofWhich', { name: r.name }) : `${r.name} (${m(r.base)})`}
            value={m(r.amount)}
            dim={pricesIncludeTax}
          />
        ))}
        <Divider my={4} />
        <Row label={pricesIncludeTax ? t('totals.totalIncl') : t('totals.total')} value={`${m(totals.total)} ${currency}`} strong />
        {preview && <Text size="xs" c="dimmed">{t('totals.preview')}</Text>}
        <span className="visually-hidden" aria-live="polite" role="status">{t('totals.announce', { total: m(announced), currency })}</span>
      </Stack>
    </Paper>
  );
}

function Row({ label, value, strong, dim }: { label: string; value: string; strong?: boolean; dim?: boolean }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 16 }}>
      <Text size={strong ? 'md' : 'sm'} fw={strong ? 700 : 400} c={dim ? 'dimmed' : undefined}>{label}</Text>
      <Text size={strong ? 'md' : 'sm'} fw={strong ? 700 : 400} className="erp-num" data-testid={strong ? 'totals-total' : undefined}>{value}</Text>
    </div>
  );
}
