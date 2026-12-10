import { Anchor, Group, Paper, Progress, SimpleGrid, Stack, Text } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { customerApi } from '@/api/sales';
import { ErrorState } from '@/shared/components/states';
import { DateText, Money } from '@/shared/components/ValueText';
import { usePermissions } from '@/shared/hooks/usePermissions';

/** Resumen del cliente (docs/07 §7.4, pestaña Documentos) desde `GET /customers/{id}/summary`: saldo, vencido, crédito y contadores. */
export function CustomerSummary({ customerId }: { customerId: string }) {
  const { t } = useTranslation('sales');
  const { can } = usePermissions();
  const q = useQuery({ queryKey: ['customer-summary', customerId], queryFn: () => customerApi.summary(customerId) });
  if (q.isLoading) return <Text c="dimmed" role="status">…</Text>;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const s = q.data;
  const limit = s.credit_limit && Number(s.credit_limit) > 0 ? Number(s.credit_limit) : null;
  const used = limit ? Math.min(100, (Number(s.credit_used) / limit) * 100) : 0;
  const links = [
    { key: 'quotes', perm: 'sales.quote.view', to: `/sales/quotes?customer_id=${customerId}`, label: `${t('customer.openQuotes')} (${s.open_quotes})` },
    { key: 'orders', perm: 'sales.order.view', to: `/sales/orders?customer_id=${customerId}`, label: `${t('customer.openOrders')} (${s.open_orders})` },
    { key: 'invoices', perm: 'sales.invoice.view', to: `/sales/invoices?customer_id=${customerId}`, label: `${t('customer.invoices')} (${s.invoices})` },
    { key: 'overdue', perm: 'sales.invoice.view', to: `/sales/invoices?customer_id=${customerId}&payment_status=overdue`, label: `${t('customer.overdueInvoices')} (${s.overdue_invoices})` },
    { key: 'payments', perm: 'treasury.payment.view', to: `/treasury/payments?direction=inbound&partner_id=${customerId}`, label: `${t('customer.payments')} (${s.payments})` },
  ];
  return (
    <Stack gap="md">
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }}>
        <Paper p="md" withBorder><Text size="sm" c="dimmed">{t('customer.balance')}</Text><Text fz="var(--erp-fs-xl)" fw={600}><Money value={s.pending_balance} currency={s.currency_code} /></Text></Paper>
        <Paper p="md" withBorder><Text size="sm" c="dimmed">{t('customer.overdue')}</Text><Text fz="var(--erp-fs-xl)" fw={600} c={Number(s.overdue_amount) > 0 ? 'var(--erp-danger-fg)' : undefined}><Money value={s.overdue_amount} currency={s.currency_code} /></Text></Paper>
        <Paper p="md" withBorder>
          <Text size="sm" c="dimmed">{t('customer.credit')}</Text>
          {limit ? (
            <>
              <Text fz="var(--erp-fs-xl)" fw={600}><Money value={s.credit_used} currency={s.currency_code} /> / <Money value={s.credit_limit ?? '0'} currency={s.currency_code} /></Text>
              <Progress value={used} aria-label={t('customer.creditUsed', { percent: Math.round(used) })} color={used >= 100 ? 'red' : used >= 80 ? 'orange' : 'blue'} mt={4} />
            </>
          ) : <Text c="dimmed">{t('customer.noLimit')}</Text>}
        </Paper>
        <Paper p="md" withBorder><Text size="sm" c="dimmed">{t('customer.invoicedYtd')}</Text><Text fz="var(--erp-fs-xl)" fw={600}><Money value={s.invoiced_ytd} currency={s.currency_code} /></Text>{s.last_invoice_date && <Text size="xs" c="dimmed">{t('customer.lastInvoice')}: <DateText value={s.last_invoice_date} /></Text>}</Paper>
      </SimpleGrid>
      {Number(s.credit_balance) > 0 && <Text size="sm">{t('customer.creditBalance')}: <Money value={s.credit_balance} currency={s.currency_code} /></Text>}
      <Group gap="lg" wrap="wrap" component="nav" aria-label={t('customer.links')}>
        {links.filter((l) => can(l.perm)).map((l) => <Anchor key={l.key} component={Link} to={l.to}>{l.label}</Anchor>)}
      </Group>
    </Stack>
  );
}
