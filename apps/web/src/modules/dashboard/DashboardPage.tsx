import { useState } from 'react';
import { BarChart } from '@mantine/charts';
import { Anchor, Button, Group, Paper, SegmentedControl, SimpleGrid, Skeleton, Stack, Table, Text, Title } from '@mantine/core';
import { IconCircleCheck, IconPlus, IconRefresh } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import Big from 'big.js';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { reportingApi, salesInvoicesApi, salesOrdersApi, type KpiOut } from '@/api/sales';
import { useSession } from '@/app/session-context';
import { allowedCreateActions } from '@/app/navModel';
import { KpiCard } from '@/shared/components/KpiCard';
import { PageHeader } from '@/shared/components/PageHeader';
import { ErrorState } from '@/shared/components/states';
import { DateText, Money } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { dayjs, todayIn } from '@/shared/lib/dates';

const KPI_LABEL: Record<string, string> = {
  sales_month: 'dashboard.kpi.salesMonth', overdue_receivables: 'dashboard.kpi.overdue', orders_pending_delivery: 'dashboard.kpi.pendingOrders', products_below_min: 'dashboard.kpi.noStock',
};

/** Dashboard por rol (docs/07 §7.2): KPIs de `/dashboard`, listas con filtros precargados y ventas por cliente; cada tarjeta carga y falla por separado. */
export function DashboardPage() {
  const { t } = useTranslation();
  const { me } = useSession();
  const { can, permissions } = usePermissions();
  const quick = allowedCreateActions(permissions);
  const kpis = useQuery({ queryKey: ['dashboard'], queryFn: reportingApi.dashboard, enabled: can('reporting.dashboard.view'), staleTime: 60_000 });
  const showInvoices = can('sales.invoice.view');
  const showOrders = can('sales.order.view');
  const showChart = can('reporting.sales.view');
  const anything = can('reporting.dashboard.view') || showInvoices || showOrders || showChart;

  return (
    <>
      <PageHeader
        title={t('dashboard.greeting', { name: me.user.name })}
        description={me.active_company.name}
        actions={can('reporting.dashboard.view') ? <Button variant="subtle" leftSection={<IconRefresh size={16} aria-hidden />} loading={kpis.isFetching} onClick={() => void kpis.refetch()}>{t('dashboard.refresh')}</Button> : undefined}
      />
      <Stack gap="lg">
        {can('reporting.dashboard.view') && (
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} aria-label={t('dashboard.kpis')} component="section">
            {kpis.isLoading && [0, 1, 2, 3].map((i) => <KpiCard key={i} label="…" loading />)}
            {kpis.isError && <KpiCard label={t('dashboard.kpis')} error onRetry={() => void kpis.refetch()} />}
            {kpis.data?.kpis.map((k) => <Kpi key={k.key} k={k} />)}
          </SimpleGrid>
        )}
        {(showInvoices || showOrders) && (
          <SimpleGrid cols={{ base: 1, lg: 2 }}>
            {showInvoices && <OverdueInvoices />}
            {showOrders && <PendingOrders />}
          </SimpleGrid>
        )}
        {showChart && <SalesByCustomer />}
        {!anything && (
          <Paper p="lg">
            <Title order={2} mb="xs">{t('dashboard.welcomeTitle')}</Title>
            <Text c="dimmed">{t('dashboard.welcomeText')}</Text>
          </Paper>
        )}
        {quick.length > 0 && (
          <Paper p="md" component="section" aria-labelledby="quick-title">
            <Title order={2} id="quick-title" mb="sm">{t('dashboard.quick')}</Title>
            <Group gap="sm">
              {quick.map((a) => (
                <Button key={a.id} component={Link} to={a.to} variant="default" leftSection={<IconPlus size={16} aria-hidden />}>{t(a.labelKey)}</Button>
              ))}
            </Group>
          </Paper>
        )}
        <Button component={Link} to="/account/password" variant="subtle" w="fit-content">{t('header.changePassword')}</Button>
      </Stack>
    </>
  );
}

function Kpi({ k }: { k: KpiOut }) {
  const { t } = useTranslation();
  const f = useCompanyFormat();
  const label = t(KPI_LABEL[k.key] ?? k.key, { defaultValue: k.key });
  const value = k.unit === 'currency' ? `${f.money(k.value)} ${k.currency_code ?? f.currency}` : f.qty(k.value, 0);
  let hint: string | undefined;
  if (k.previous_value != null && new Big(k.previous_value).gt(0)) {
    const pct = new Big(k.value).minus(k.previous_value).div(k.previous_value).times(100);
    hint = t('dashboard.vsPrevious', { sign: pct.gte(0) ? '▲' : '▼', percent: f.money(pct.abs().toString(), 1) });
  }
  const defKey = KPI_LABEL[k.key] ? `${KPI_LABEL[k.key]}Def` : undefined;
  return <KpiCard label={label} value={value} hint={hint} definition={defKey ? t(defKey) : undefined} link={k.link ?? undefined} updatedAt={f.dateTime(k.computed_at)} />;
}

function CardShell({ title, to, linkLabel, children }: { title: string; to: string; linkLabel: string; children: React.ReactNode }) {
  return (
    <Paper p="md" component="section" aria-label={title}>
      <Group justify="space-between" mb="xs"><Title order={2} fz="var(--erp-fs-lg)">{title}</Title><Anchor component={Link} to={to} size="sm">{linkLabel}</Anchor></Group>
      {children}
    </Paper>
  );
}

function OverdueInvoices() {
  const { t } = useTranslation('sales');
  const { me } = useSession();
  const today = todayIn(me.active_company.timezone);
  const q = useQuery({ queryKey: ['dash-overdue'], queryFn: () => salesInvoicesApi.list({ page: 1, page_size: 5, sort: 'date', filters: { payment_status: 'overdue' } }) });
  return (
    <CardShell title={t('dashboard.overdueTitle')} to="/sales/invoices?payment_status=overdue" linkLabel={t('dashboard.seeAll')}>
      {q.isLoading && <Skeleton height={80} />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && q.data.items.length === 0 && <Group gap="xs" role="status"><IconCircleCheck size={18} aria-hidden /><Text>{t('dashboard.noOverdue')}</Text></Group>}
      {q.data && q.data.items.length > 0 && (
        <Table aria-label={t('dashboard.overdueTitle')} verticalSpacing={4}>
          <Table.Tbody>
            {q.data.items.map((i) => (
              <Table.Tr key={i.id}>
                <Table.Td><Anchor component={Link} to={`/sales/invoices/${i.id}`}>{i.number ?? t('invoices.draftNumber')}</Anchor><Text size="xs" c="dimmed">{i.partner.name}</Text></Table.Td>
                <Table.Td><DocStatusBadge status="overdue" /><Text size="xs" c="dimmed">{i.due_date ? t('dashboard.daysLate', { count: Math.max(0, dayjs(today).diff(dayjs(i.due_date), 'day')) }) : ''}</Text></Table.Td>
                <Table.Td ta="right"><Money value={i.amount_residual} /></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
    </CardShell>
  );
}

function PendingOrders() {
  const { t } = useTranslation('sales');
  const q = useQuery({ queryKey: ['dash-orders'], queryFn: () => salesOrdersApi.list({ page: 1, page_size: 20, sort: 'promised_date', filters: { status: 'confirmed' } }) });
  const items = (q.data?.items ?? []).filter((o) => o.delivery_status !== 'delivered').slice(0, 5);
  return (
    <CardShell title={t('dashboard.pendingTitle')} to="/sales/orders?status=confirmed" linkLabel={t('dashboard.seeAll')}>
      {q.isLoading && <Skeleton height={80} />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && items.length === 0 && <Group gap="xs" role="status"><IconCircleCheck size={18} aria-hidden /><Text>{t('dashboard.noPending')}</Text></Group>}
      {items.length > 0 && (
        <Table aria-label={t('dashboard.pendingTitle')} verticalSpacing={4}>
          <Table.Tbody>
            {items.map((o) => (
              <Table.Tr key={o.id}>
                <Table.Td><Anchor component={Link} to={`/sales/orders/${o.id}`}>{o.number}</Anchor><Text size="xs" c="dimmed">{o.partner.name}</Text></Table.Td>
                <Table.Td><DocStatusBadge status={o.delivery_status} /></Table.Td>
                <Table.Td ta="right"><Text size="xs" c="dimmed"><DateText value={o.promised_date} /></Text></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
    </CardShell>
  );
}

function SalesByCustomer() {
  const { t } = useTranslation('sales');
  const f = useCompanyFormat();
  const { me } = useSession();
  const [asTable, setAsTable] = useState(false);
  const today = todayIn(me.active_company.timezone);
  const query = { group_by: 'customer' as const, date_from: dayjs(today).startOf('month').format('YYYY-MM-DD'), date_to: today };
  const q = useQuery({ queryKey: ['dash-sales-customer', query], queryFn: () => reportingApi.sales(query) });
  const rows = (q.data?.rows ?? []).slice(0, 5);
  return (
    <CardShell title={t('dashboard.byCustomerTitle')} to="/reports/sales" linkLabel={t('dashboard.report')}>
      {q.isLoading && <Skeleton height={120} />}
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && rows.length === 0 && <Text c="dimmed" role="status">{t('dashboard.noSales')}</Text>}
      {rows.length > 0 && (
        <Stack gap="xs">
          <SegmentedControl size="xs" w="fit-content" aria-label={t('report.view')} value={asTable ? 'table' : 'chart'} onChange={(v) => setAsTable(v === 'table')} data={[{ value: 'chart', label: t('report.chart') }, { value: 'table', label: t('report.table') }]} />
          {asTable ? (
            <Table aria-label={t('dashboard.byCustomerTitle')} verticalSpacing={4}><Table.Tbody>{rows.map((r) => <Table.Tr key={r.key_id ?? r.key_name}><Table.Td>{r.key_name}</Table.Td><Table.Td ta="right"><Money value={r.net_amount} /></Table.Td></Table.Tr>)}</Table.Tbody></Table>
          ) : (
            <BarChart h={Math.max(140, rows.length * 40)} data={rows.map((r) => ({ name: r.key_name, value: Number(r.net_amount) }))} dataKey="name" orientation="vertical" series={[{ name: 'value', color: 'blue.6', label: t('report.net') }]} valueFormatter={(v) => f.money(String(v))} withLegend={false} yAxisProps={{ width: 140 }} aria-label={t('dashboard.byCustomerTitle')} />
          )}
        </Stack>
      )}
    </CardShell>
  );
}
