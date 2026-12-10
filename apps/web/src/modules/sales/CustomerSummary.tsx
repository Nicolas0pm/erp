import { Anchor, Group, Paper, Progress, SimpleGrid, Stack, Text } from '@mantine/core';
import { useQueries, useQuery } from '@tanstack/react-query';
import Big from 'big.js';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { deliveriesApi, quotesApi, salesInvoicesApi, salesOrdersApi } from '@/api/manual/sales';
import { paymentsApi } from '@/api/docs';
import { Money } from '@/shared/components/ValueText';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { compareDecimal } from '@/shared/lib/money';

const one = (filters: Record<string, string>) => ({ page: 1, page_size: 1, filters });

/**
 * Resumen del cliente (docs/07 §7.4, pestaña Documentos): saldo pendiente, vencido, consumo del crédito y contadores.
 * El contrato no tiene un endpoint de resumen (I-08): se calcula con los listados filtrados por cliente (hasta 100 facturas abiertas).
 */
export function CustomerSummary({ customerId, creditLimit }: { customerId: string; creditLimit: string | null }) {
  const { t } = useTranslation('sales');
  const { can } = usePermissions();
  const f = { customer_id: customerId };
  const counts = [
    { key: 'quotes', perm: 'sales.quote.view', to: `/sales/quotes?customer_id=${customerId}`, q: () => quotesApi.list(one(f)) },
    { key: 'orders', perm: 'sales.order.view', to: `/sales/orders?customer_id=${customerId}`, q: () => salesOrdersApi.list(one(f)) },
    { key: 'deliveries', perm: 'sales.delivery.view', to: `/sales/deliveries?customer_id=${customerId}`, q: () => deliveriesApi.list(one(f)) },
    { key: 'invoices', perm: 'sales.invoice.view', to: `/sales/invoices?customer_id=${customerId}`, q: () => salesInvoicesApi.list(one(f)) },
    { key: 'payments', perm: 'treasury.payment.view', to: `/treasury/payments?direction=inbound&partner_id=${customerId}`, q: () => paymentsApi.list(one({ direction: 'inbound', partner_id: customerId })) },
  ] as const;
  const queries = useQueries({
    queries: counts.map((c) => ({ queryKey: ['customer-summary', customerId, c.key], queryFn: () => c.q() as Promise<{ total: number }>, enabled: can(c.perm) })),
  });
  const results = counts.map((c, i) => ({ c, r: queries[i] }));
  const open = useQuery({
    queryKey: ['customer-summary', customerId, 'open'],
    queryFn: () => salesInvoicesApi.list({ page: 1, page_size: 100, filters: { customer_id: customerId, status: 'confirmed' } }),
    enabled: can('sales.invoice.view'),
  });
  const items = (open.data?.items ?? []).filter((i) => compareDecimal(i.amount_residual, '0') !== 0);
  const balance = items.reduce((s, i) => s.plus(i.amount_residual), new Big(0));
  const overdue = items.filter((i) => i.payment_status === 'overdue').reduce((s, i) => s.plus(i.amount_residual), new Big(0));
  const limit = creditLimit && compareDecimal(creditLimit, '0') > 0 ? new Big(creditLimit) : null;
  const used = limit ? Math.min(100, balance.div(limit).times(100).toNumber()) : 0;

  return (
    <Stack gap="md">
      {can('sales.invoice.view') && (
        <SimpleGrid cols={{ base: 1, sm: 3 }}>
          <Paper p="md" withBorder><Text size="sm" c="dimmed">{t('customer.balance')}</Text><Text fz="var(--erp-fs-xl)" fw={600}>{open.isLoading ? '…' : <Money value={balance.toString()} />}</Text></Paper>
          <Paper p="md" withBorder><Text size="sm" c="dimmed">{t('customer.overdue')}</Text><Text fz="var(--erp-fs-xl)" fw={600} c={overdue.gt(0) ? 'var(--erp-danger-fg)' : undefined}>{open.isLoading ? '…' : <Money value={overdue.toString()} />}</Text></Paper>
          <Paper p="md" withBorder>
            <Text size="sm" c="dimmed">{t('customer.credit')}</Text>
            {limit ? (
              <>
                <Text fz="var(--erp-fs-xl)" fw={600}><Money value={balance.toString()} /> / <Money value={limit.toString()} /></Text>
                <Progress value={used} aria-label={t('customer.creditUsed', { percent: Math.round(used) })} color={used >= 100 ? 'red' : used >= 80 ? 'orange' : 'blue'} mt={4} />
              </>
            ) : <Text c="dimmed">{t('customer.noLimit')}</Text>}
          </Paper>
        </SimpleGrid>
      )}
      {open.isError && <Text size="sm" c="var(--erp-danger-fg)" role="alert">{t('customer.error')}</Text>}
      {(open.data?.total ?? 0) > 100 && <Text size="xs" c="dimmed">{t('customer.truncated')}</Text>}
      <Group gap="lg" wrap="wrap" component="nav" aria-label={t('customer.links')}>
        {results.filter(({ c }) => can(c.perm)).map(({ c, r }) => (
          <Anchor key={c.key} component={Link} to={c.to}>{t(`customer.${c.key}`)} ({r?.data?.total ?? '…'})</Anchor>
        ))}
      </Group>
    </Stack>
  );
}
