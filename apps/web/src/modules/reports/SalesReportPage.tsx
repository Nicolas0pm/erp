import { useState } from 'react';
import { BarChart } from '@mantine/charts';
import { Alert, Button, Checkbox, Group, Paper, SegmentedControl, Select, Stack, Table, Text, Title } from '@mantine/core';
import { IconDownload } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { downloadUrl } from '@/api/http';
import { reportingApi } from '@/api/sales';
import { useSession } from '@/app/session-context';
import { DateField } from '@/shared/components/DateFields';
import { EmptyState, ErrorState, TableSkeleton } from '@/shared/components/states';
import { PageHeader } from '@/shared/components/PageHeader';
import { Money } from '@/shared/components/ValueText';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { dayjs, todayIn } from '@/shared/lib/dates';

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
  const query = { group_by: groupBy as GroupBy, date_from: from, date_to: to, include_credit_notes: credits };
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

/** Antigüedad de cobros (`GET /reports/receivables-aging`): pendiente por cliente y tramo de vencimiento. */
function AgingPanel({ today }: { today: string }) {
  const { t } = useTranslation('sales');
  const q = useQuery({ queryKey: ['aging', today], queryFn: () => reportingApi.aging(today) });
  const buckets = ['not_due', 'd1_30', 'd31_60', 'd61_90', 'd90_plus'] as const;
  const rows = q.data?.rows ?? [];
  const nonZero = (v: string) => v !== '0' && Number(v) !== 0;
  return (
    <Paper p="md" component="section" aria-label={t('aging.title')}>
      <Stack gap="sm">
        <Title order={2} fz="var(--erp-fs-lg)">{t('aging.title')}</Title>
        {q.isLoading && <TableSkeleton columns={7} rows={3} />}
        {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
        {q.data && rows.length === 0 && <EmptyState title={t('aging.empty')} />}
        {rows.length > 0 && (
          <Table aria-label={t('aging.title')} verticalSpacing={6}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>{t('list.customer')}</Table.Th>
                {buckets.map((b) => <Table.Th key={b} ta="right">{t(`aging.buckets.${b}`)}</Table.Th>)}
                <Table.Th ta="right">{t('report.total')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {rows.map((r) => (
                <Table.Tr key={r.partner_id}>
                  <Table.Td>{r.partner_name}</Table.Td>
                  {buckets.map((b) => <Table.Td key={b} ta="right">{nonZero(r[b]) ? <Money value={r[b]} /> : '—'}</Table.Td>)}
                  <Table.Td ta="right"><Money value={r.total} /></Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
            {q.data?.totals && (
              <Table.Tfoot>
                <Table.Tr>
                  <Table.Th>{t('report.total')}</Table.Th>
                  {buckets.map((b) => <Table.Th key={b} ta="right"><Money value={q.data!.totals![b]} /></Table.Th>)}
                  <Table.Th ta="right"><Money value={q.data.totals.total} /></Table.Th>
                </Table.Tr>
              </Table.Tfoot>
            )}
          </Table>
        )}
        {q.data && <Text size="xs" c="dimmed">{t('aging.asOf', { date: q.data.as_of })}</Text>}
      </Stack>
    </Paper>
  );
}
