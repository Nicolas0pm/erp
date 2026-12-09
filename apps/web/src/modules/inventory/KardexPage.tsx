import { Alert, Anchor, Group, Pagination, Select, Stack, Table, Text } from '@mantine/core';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Link, useParams, useSearchParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { stockApi } from '@/api/manual/client';
import { DateField } from '@/shared/components/DateFields';
import { EmptyState, ErrorState, TableSkeleton } from '@/shared/components/states';
import { Money, Qty, DateText } from '@/shared/components/ValueText';
import { PageHeader } from '@/shared/components/PageHeader';
import { docHref } from '@/shared/documents/RelatedDocuments';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { useWarehouseOptions } from '@/modules/masterdata/lookups';
import { compareDecimal } from '@/shared/lib/money';
import { isApiError } from '@/api/http';

const PAGE_SIZE = 50;

/** Kardex de un producto: saldo acumulado y valorado calculado en el servidor, entradas y salidas en columnas separadas. */
export function KardexPage() {
  const { productId = '' } = useParams();
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const f = useCompanyFormat();
  const warehouses = useWarehouseOptions();
  const [sp, setSp] = useSearchParams();
  const warehouse = sp.get('warehouse_id') ?? '';
  const from = sp.get('date_from') ?? '';
  const to = sp.get('date_to') ?? '';
  const page = Math.max(1, Number(sp.get('page') ?? '1') || 1);
  const set = (k: string, v: string | null) =>
    setSp((prev) => {
      const n = new URLSearchParams(prev);
      if (v) n.set(k, v);
      else n.delete(k);
      if (k !== 'page') n.delete('page');
      return n;
    }, { replace: true });

  const query = { warehouse_id: warehouse || undefined, date_from: from || undefined, date_to: to || undefined };
  const q = useQuery({
    queryKey: ['kardex', productId, warehouse, from, to, page],
    queryFn: () => stockApi.kardex(productId, { ...query, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  const k = q.data;
  const pages = Math.max(1, Math.ceil((k?.total ?? 0) / PAGE_SIZE));
  const showCost = k?.rows.some((r) => r.avg_cost_after !== undefined) ?? false;

  if (isApiError(q.error) && q.error.code === 'PRODUCT_IS_SERVICE') {
    return <Alert color="gray" role="status">{t('kardex.service')}</Alert>;
  }
  return (
    <>
      <PageHeader
        title={t('kardex.title', { product: k ? `${k.product.sku} ${k.product.name}` : '' })}
        breadcrumbs={[{ label: tc('nav.groups.inventory') }, { label: t('stock.title'), to: '/inventory/stock' }, { label: t('kardex.crumb') }]}
      />
      <Stack gap="md">
        <Group align="flex-end" gap="sm">
          {warehouses.length > 1 && <Select label={t('inventory.warehouse')} data={warehouses} value={warehouse || null} onChange={(v) => set('warehouse_id', v)} clearable placeholder={t('kardex.allWarehouses')} />}
          <DateField label={t('kardex.from')} value={from || null} onChange={(v) => set('date_from', v)} format={f.dateFormat} />
          <DateField label={t('kardex.to')} value={to || null} onChange={(v) => set('date_to', v)} format={f.dateFormat} />
          {k && (
            <Text size="sm" c="dimmed" ml="auto" data-testid="kardex-opening">
              {t('kardex.opening')}: <Qty fixed value={k.opening.quantity} />{k.opening.value !== undefined && <> · <Money value={k.opening.value} /></>}
            </Text>
          )}
        </Group>
        {q.isLoading && <TableSkeleton columns={8} />}
        {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
        {k && k.rows.length === 0 && <EmptyState title={t('kardex.empty')} variant="filtered" />}
        {k && k.rows.length > 0 && (
          <div style={{ overflowX: 'auto' }}>
            <Table aria-label={t('kardex.caption')} stickyHeader verticalSpacing={6} highlightOnHover>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('kardex.date')}</Table.Th><Table.Th>{t('kardex.type')}</Table.Th><Table.Th>{t('kardex.source')}</Table.Th>
                  <Table.Th>{t('inventory.warehouse')}</Table.Th>
                  <Table.Th ta="right">{t('kardex.in')}</Table.Th><Table.Th ta="right">{t('kardex.out')}</Table.Th><Table.Th ta="right">{t('kardex.balance')}</Table.Th>
                  {showCost && <><Table.Th ta="right">{t('kardex.unitCost')}</Table.Th><Table.Th ta="right">{t('kardex.balanceValue')}</Table.Th></>}
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {k.rows.map((r) => {
                  const href = r.move.source ? docHref(r.move.source) : null;
                  const hasIn = compareDecimal(r.qty_in, '0') > 0;
                  const hasOut = compareDecimal(r.qty_out, '0') > 0;
                  return (
                    <Table.Tr key={r.move.id}>
                      <Table.Td><DateText value={r.move.date} /></Table.Td>
                      <Table.Td>{t(`inventory.moveTypes.${r.move.move_type}`, { defaultValue: r.move.move_type })}</Table.Td>
                      <Table.Td>{r.move.source ? (href ? <Anchor component={Link} to={href} size="sm">{r.move.source.number ?? t('list.noNumber')}</Anchor> : r.move.source.number) : ''}</Table.Td>
                      <Table.Td>{r.move.warehouse.name}</Table.Td>
                      <Table.Td ta="right" c={hasIn ? 'var(--erp-success-fg)' : undefined}>{hasIn ? <>+<Qty fixed value={r.qty_in} /></> : '—'}</Table.Td>
                      <Table.Td ta="right" c={hasOut ? 'var(--erp-danger-fg)' : undefined}>{hasOut ? <>−<Qty fixed value={r.qty_out} /></> : '—'}</Table.Td>
                      <Table.Td ta="right"><Qty fixed value={r.balance_qty} /></Table.Td>
                      {showCost && <><Table.Td ta="right">{r.avg_cost_after !== undefined ? <Money value={r.avg_cost_after} decimals={4} /> : ''}</Table.Td><Table.Td ta="right">{r.balance_value !== undefined ? <Money value={r.balance_value} /> : ''}</Table.Td></>}
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
          </div>
        )}
        {k && k.total > PAGE_SIZE && (
          <Group justify="space-between">
            <Text size="sm" c="dimmed">{t('kardex.showing', { from: (page - 1) * PAGE_SIZE + 1, to: Math.min(k.total, page * PAGE_SIZE), total: k.total })}</Text>
            <Pagination total={pages} value={page} onChange={(p) => set('page', String(p))} />
          </Group>
        )}
      </Stack>
    </>
  );
}
