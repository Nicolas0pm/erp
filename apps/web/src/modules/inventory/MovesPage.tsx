import { Anchor, Text } from '@mantine/core';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { stockApi } from '@/api/manual/client';
import type { StockMoveOut } from '@/api/manual/types';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateText, Money, Qty } from '@/shared/components/ValueText';
import { docHref } from '@/shared/documents/RelatedDocuments';
import { useWarehouseOptions } from '@/modules/masterdata/lookups';

const MOVE_TYPES = ['purchase_in', 'sale_out', 'adjustment_in', 'adjustment_out'];

/** Listado global de movimientos de stock (sin saldo acumulado). */
export function MovesPage() {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const warehouses = useWarehouseOptions();
  const columns: DataTableColumn<StockMoveOut>[] = [
    { id: 'date', header: t('kardex.date'), meta: { sortKey: 'date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.date} /> },
    { id: 'type', header: t('kardex.type'), cell: ({ row }) => t(`inventory.moveTypes.${row.original.move_type}`, { defaultValue: row.original.move_type }) },
    { id: 'product', header: t('stock.product'), cell: ({ row }) => <Text size="sm"><Text component="span" ff="monospace">{row.original.product.sku}</Text> {row.original.product.name}</Text> },
    { id: 'warehouse', header: t('inventory.warehouse'), cell: ({ row }) => row.original.warehouse.name },
    { id: 'qty', header: t('moves.quantity'), meta: { type: 'qty' }, cell: ({ row }) => <>{row.original.direction < 0 ? '−' : '+'}<Qty fixed value={row.original.quantity} /></> },
    { id: 'cost', header: t('kardex.unitCost'), meta: { type: 'money', defaultHidden: true }, cell: ({ row }) => (row.original.unit_cost ? <Money value={row.original.unit_cost} decimals={4} /> : '') },
    {
      id: 'source', header: t('kardex.source'),
      cell: ({ row }) => {
        const s = row.original.source;
        const href = s ? docHref(s) : null;
        return s ? (href ? <Anchor component={Link} to={href} size="sm">{s.number ?? t('list.noNumber')}</Anchor> : s.number) : '';
      },
    },
  ];
  return (
    <>
      <PageHeader title={t('moves.title')} breadcrumbs={[{ label: tc('nav.groups.inventory') }, { label: t('moves.title') }]} />
      <DataTable<StockMoveOut>
        queryKey="stock-moves"
        caption={t('moves.title')}
        columns={columns}
        fetcher={(p) => stockApi.moves(p)}
        hideSearch
        filters={[
          ...(warehouses.length > 1 ? [{ key: 'warehouse_id', label: t('inventory.warehouse'), type: 'select' as const, options: warehouses }] : []),
          { key: 'move_type', label: t('kardex.type'), type: 'select', options: MOVE_TYPES.map((m) => ({ value: m, label: t(`inventory.moveTypes.${m}`) })) },
        ]}
        exportPath="/inventory/moves"
        exportPermission="inventory.stock.export"
        emptyState={{ title: t('moves.empty') }}
      />
    </>
  );
}
