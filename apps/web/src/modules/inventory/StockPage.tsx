import { Text } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { stockApi } from '@/api/manual/client';
import type { StockRow } from '@/api/manual/types';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { Money, Qty } from '@/shared/components/ValueText';
import { useCategoryOptions, useWarehouseOptions } from '@/modules/masterdata/lookups';
import { compareDecimal } from '@/shared/lib/money';

/** Existencias por producto y almacén (docs/07 §7.14). Fila -> kardex. Disponible <= 0: icono y negrita, no solo color. */
export function StockPage() {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const warehouses = useWarehouseOptions();
  const categories = useCategoryOptions();
  const yesNo = [{ value: 'true', label: tc('common.yes') }];
  const columns: DataTableColumn<StockRow>[] = [
    { id: 'product', header: t('stock.product'), meta: { sortKey: 'product', minWidth: 240 }, cell: ({ row }) => <Text size="sm"><Text component="span" ff="monospace">{row.original.product.sku}</Text> {row.original.product.name}</Text> },
    ...(warehouses.length > 1
      ? [{ id: 'warehouse', header: t('inventory.warehouse'), cell: ({ row }: { row: { original: StockRow } }) => row.original.warehouse.name } as DataTableColumn<StockRow>]
      : []),
    { id: 'on_hand', header: t('stock.onHand'), meta: { type: 'qty', sortKey: 'on_hand' }, cell: ({ row }) => <Qty fixed value={row.original.on_hand} uom={row.original.product.uom_code} /> },
    { id: 'reserved', header: t('stock.reserved'), meta: { type: 'qty' }, cell: ({ row }) => <Qty fixed value={row.original.reserved} /> },
    {
      id: 'available', header: t('stock.available'), meta: { type: 'qty' },
      cell: ({ row }) => {
        const low = compareDecimal(row.original.available, '0') <= 0;
        return (
          <Text component="span" fw={low ? 700 : undefined}>
            {low && <IconAlertTriangle size={14} aria-label={t('stock.lowAvailable')} role="img" style={{ verticalAlign: 'middle', marginRight: 4 }} />}
            <Qty fixed value={row.original.available} />
          </Text>
        );
      },
    },
    { id: 'incoming', header: t('stock.incoming'), meta: { type: 'qty' }, cell: ({ row }) => <Qty fixed value={row.original.incoming} /> },
    { id: 'avg_cost', header: t('stock.avgCost'), meta: { type: 'money', defaultHidden: true }, cell: ({ row }) => (row.original.avg_cost ? <Money value={row.original.avg_cost} decimals={4} /> : '') },
    { id: 'value', header: t('stock.value'), meta: { type: 'money', defaultHidden: true }, cell: ({ row }) => (row.original.value ? <Money value={row.original.value} /> : '') },
  ];
  return (
    <>
      <PageHeader title={t('stock.title')} breadcrumbs={[{ label: tc('nav.groups.inventory') }, { label: t('stock.title') }]} />
      <DataTable<StockRow>
        queryKey="stock"
        caption={t('stock.title')}
        columns={columns}
        fetcher={(p) => stockApi.list(p)}
        getRowId={(r) => `${r.product.id}:${r.warehouse.id}`}
        searchPlaceholder={t('stock.search')}
        filters={[
          ...(warehouses.length > 1 ? [{ key: 'warehouse_id', label: t('inventory.warehouse'), type: 'select' as const, options: warehouses }] : []),
          { key: 'category_id', label: t('stock.category'), type: 'select', options: categories },
          { key: 'only_with_stock', label: t('stock.onlyWithStock'), type: 'select', options: yesNo },
          { key: 'only_negative', label: t('stock.onlyNegative'), type: 'select', options: yesNo },
        ]}
        rowHref={(r) => `/inventory/stock/${r.product.id}/kardex?warehouse_id=${r.warehouse.id}`}
        exportPath="/inventory/stock"
        exportPermission="inventory.stock.export"
        emptyState={{ title: t('stock.empty'), description: t('stock.emptyHint') }}
      />
    </>
  );
}
