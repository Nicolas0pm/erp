import { useMemo, useState } from 'react';
import { BarChart } from '@mantine/charts';
import { Alert, Button, Checkbox, Group, Paper, SegmentedControl, Select, Stack, Table, Text, Title } from '@mantine/core';
import { IconDownload } from '@tabler/icons-react';
import { useQueries, useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { downloadUrl } from '@/api/http';
import { reportingApi, salesInvoicesApi } from '@/api/manual/sales';
import { useSession } from '@/app/session-context';
import { DateField } from '@/shared/components/DateFields';
import { EmptyState, ErrorState, TableSkeleton } from '@/shared/components/states';
import { PageHeader } from '@/shared/components/PageHeader';
import { Money } from '@/shared/components/ValueText';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { dayjs, todayIn } from '@/shared/lib/dates';
import { AGING_BUCKETS, computeAging } from './aging';

type GroupBy = 'customer' | 'product' | 'category' | 'salesperson';

/** Informe de ventas (tabla y gráfico) y antigüedad de saldos de cobros (docs/07 §7.21). */
export function SalesReportPage() {
  const { t } = useTranslation('sales');
  const { t: tc } = useTranslation();
  const { me } = useSession();
  const { can } = usePermissions();
  const f = useCompanyFormat();
  const today = todayIn(me.active_company.timezone);
  const [groupBy, setGroupBy] = useState<GroupBy>('customer');
  const [from, setFrom] = useState(dayjs(today).startOf('month').format('YYYY-MM-DD'));
  const [to, setTo] = useState(today);
  const [credits, setCredits] = useState(true);
  const [asTable, setAsTable] = useState(false);
  const rangeOk = !!from && !!to && to >= from && dayjs(to).diff(dayjs(from), 'day') <= 366;
  const query = { group_by: groupBy, date_from: from, date_to: to, include_credit_notes: credits };
  const report = useQuery({ queryKey: ['report-sales', query], queryFn: () => reportingApi.sales(query), enabled: rangeOk && can('reporting.sales.view') });

  const data = (report.data?.rows ?? []).map((r) => ({ name: r.key_name, value: Number(r.net_amount) }));
  return (
    <>
      <PageHeader title={t('report.title')} breadcrumbs={[{ label: tc('nav.groups.reports') }, { label: t('report.title') }]} />
      <Stack gap="lg">
        {can('reporting.sales.view') && (
          <Paper p="md" component="section" aria-label={t('report.title')}>
            <Stack gap="md">
              <Group align="flex-end" gap="sm" wrap="wrap">
                <Select label={t('report.groupBy')} allowDeselect={false} value={groupBy} onChange={(v) => setGroupBy((v as GroupBy) ?? 'customer')} data={(['customer', 'product', 'category', 'salesperson'] as const).map((g) => ({ value: g, label: t(`report.groups.${g}`) }))} />
                <DateField label={t('report.from')} value={from || null} onChange={(v) => setFrom(v ?? '')} format={f.dateFormat} clearable={false} />
                <DateField label={t('report.to')} value={to || null} onChange={(v) => setTo(v ?? '')} format={f.dateFormat} clearable={false} />
                <Checkbox label={t('report.includeCredits')} checked={credits} onChange={(e) => setCredits(e.currentTarget.checked)} mb={6} />
                {can('reporting.sales.export') && rangeOk && (
                  <Button component="a" variant="default" leftSection={<IconDownload size={16} aria-hidden />} href={downloadUrl('/reports/sales/export', { ...query, format: 'csv' })}>{t('report.export')}</Button>
                )}
              </Group>
              {!rangeOk && <Alert color="orange" role="alert">{t('report.rangeInvalid')}</Alert>}
              {rangeOk && report.isLoading && <TableSkeleton columns={4} rows={4} />}
              {report.isError && <ErrorState error={report.error} onRetry={() => void report.refetch()} />}
              {report.data && report.data.rows.length === 0 && <EmptyState title={t('report.empty')} variant="filtered" />}
              {report.data && report.data.rows.length > 0 && (
                <>
                  <SegmentedControl aria-label={t('report.view')} value={asTable ? 'table' : 'chart'} onChange={(v) => setAsTable(v === 'table')} data={[{ value: 'chart', label: t('report.chart') }, { value: 'table', label: t('report.table') }]} w="fit-content" />
                  {!asTable && (
                    <BarChart h={Math.max(160, data.length * 36)} data={data.slice(0, 15)} dataKey="name" orientation="vertical" series={[{ name: 'value', color: 'blue.6', label: t('report.net') }]} valueFormatter={(v) => f.money(String(v))} withLegend={false} yAxisProps={{ width: 140 }} aria-label={t('report.chartLabel')} />
                  )}
                  {asTable && (
                    <Table aria-label={t('report.title')} verticalSpacing={6}>
                      <Table.Thead><Table.Tr><Table.Th>{t(`report.groups.${groupBy}`)}</Table.Th>{groupBy === 'product' && <Table.Th ta="right">{t('report.quantity')}</Table.Th>}<Table.Th ta="right">{t('report.invoiceCount')}</Table.Th><Table.Th ta="right">{t('report.net')}</Table.Th></Table.Tr></Table.Thead>
                      <Table.Tbody>
                        {report.data.rows.map((r) => (
                          <Table.Tr key={r.key_id ?? r.key_name}><Table.Td>{r.key_code ? `${r.key_code} · ${r.key_name}` : r.key_name}</Table.Td>{groupBy === 'product' && <Table.Td ta="right">{r.quantity ?? ''}</Table.Td>}<Table.Td ta="right">{r.invoice_count}</Table.Td><Table.Td ta="right"><Money value={r.net_amount} /></Table.Td></Table.Tr>
                        ))}
                      </Table.Tbody>
                      <Table.Tfoot><Table.Tr><Table.Th>{t('report.total')}</Table.Th>{groupBy === 'product' && <Table.Th />}<Table.Th ta="right">{report.data.totals.invoice_count}</Table.Th><Table.Th ta="right"><Money value={report.data.totals.net_amount} /></Table.Th></Table.Tr></Table.Tfoot>
                    </Table>
                  )}
                  <Text size="xs" c="dimmed">{t('report.generatedAt', { time: f.dateTime(report.data.generated_at) })}</Text>
                </>
              )}
            </Stack>
          </Paper>
        )}
        {can('sales.invoice.view') && <AgingPanel today={today} />}
        {!can('reporting.sales.view') && !can('sales.invoice.view') && <Alert color="gray" role="status">{t('report.noAccess')}</Alert>}
      </Stack>
    </>
  );
}

/** Antigüedad de cobros calculada en cliente con las facturas confirmadas con pendiente (primeras 100 por estado de cobro). */
function AgingPanel({ today }: { today: string }) {
  const { t } = useTranslation('sales');
  const statuses = ['pending', 'partial', 'overdue'] as const;
  const results = useQueries({
    queries: statuses.map((s) => ({ queryKey: ['aging', s], queryFn: () => salesInvoicesApi.list({ page: 1, page_size: 100, filters: { status: 'confirmed', type: 'invoice', payment_status: s } }) })),
  });
  const loading = results.some((r) => r.isLoading);
  const failed = results.find((r) => r.isError);
  const items = useMemo(() => results.flatMap((r) => r.data?.items ?? []), [results]);
  const truncated = results.some((r) => (r.data?.total ?? 0) > 100);
  const aging = useMemo(() => computeAging(items.map((i) => ({ partnerId: i.partner.id, partnerName: i.partner.name, due_date: i.due_date, residual: i.amount_residual })), today), [items, today]);
  return (
    <Paper p="md" component="section" aria-label={t('aging.title')}>
      <Stack gap="sm">
        <Title order={2} fz="var(--erp-fs-lg)">{t('aging.title')}</Title>
        {loading && <TableSkeleton columns={7} rows={3} />}
        {failed && <ErrorState error={failed.error} onRetry={() => results.forEach((r) => void r.refetch())} />}
        {!loading && !failed && aging.rows.length === 0 && <EmptyState title={t('aging.empty')} />}
        {!loading && aging.rows.length > 0 && (
          <Table aria-label={t('aging.title')} verticalSpacing={6}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('list.customer')}</Table.Th>
                {AGING_BUCKETS.map((b) => <Table.Th key={b} ta="right">{t(`aging.buckets.${b}`)}</Table.Th>)}
                <Table.Th ta="right">{t('report.total')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {aging.rows.map((r) => (
                <Table.Tr key={r.partnerId}>
                  <Table.Td>{r.partnerName}</Table.Td>
                  {AGING_BUCKETS.map((b) => <Table.Td key={b} ta="right">{r.buckets[b] === '0' ? '—' : <Money value={r.buckets[b]} />}</Table.Td>)}
                  <Table.Td ta="right"><Money value={r.total} /></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
            <Table.Tfoot>
              <Table.Tr>
                <Table.Th>{t('report.total')}</Table.Th>
                {AGING_BUCKETS.map((b) => <Table.Th key={b} ta="right"><Money value={aging.totals[b]} /></Table.Th>)}
                <Table.Th ta="right"><Money value={aging.total} /></Table.Th>
              </Table.Tr>
            </Table.Tfoot>
          </Table>
        )}
        {truncated && <Text size="xs" c="dimmed">{t('aging.truncated')}</Text>}
      </Stack>
    </Paper>
  );
}
