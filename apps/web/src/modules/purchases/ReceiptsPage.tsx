import { Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { receiptsApi } from '@/api/manual/client';
import type { ReceiptListItem } from '@/api/manual/types';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateText } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';

/** Listado de recepciones. El alta siempre parte de una orden (se crean desde la ficha de la orden). */
export function ReceiptsPage() {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const columns: DataTableColumn<ReceiptListItem>[] = [
    { id: 'number', header: t('list.number'), meta: { sortKey: 'number' }, cell: ({ row }) => <Text fw={500}>{row.original.number}</Text> },
    { id: 'date', header: t('list.date'), meta: { sortKey: 'date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.date} /> },
    { id: 'supplier', header: t('orders.supplier'), cell: ({ row }) => row.original.partner.name },
    { id: 'order', header: t('receipts.order'), cell: ({ row }) => row.original.order_number },
    { id: 'warehouse', header: t('inventory.warehouse'), cell: ({ row }) => row.original.warehouse.name },
    { id: 'note', header: t('receipts.deliveryNote'), cell: ({ row }) => row.original.supplier_delivery_note ?? '' },
    { id: 'status', header: t('list.status'), cell: ({ row }) => <DocStatusBadge status={row.original.status} /> },
  ];
  return (
    <>
      <PageHeader title={t('receipts.title')} description={t('receipts.description')} breadcrumbs={[{ label: tc('nav.groups.purchases') }, { label: t('receipts.title') }]} />
      <DataTable<ReceiptListItem>
        queryKey="purchase-receipts"
        caption={t('receipts.title')}
        columns={columns}
        fetcher={(p) => receiptsApi.list(p)}
        searchPlaceholder={t('receipts.search')}
        filters={[{ key: 'status', label: t('list.status'), type: 'select', options: ['draft', 'validated', 'cancelled'].map((s) => ({ value: s, label: tc(`status.${s}`) })) }]}
        rowHref={(r) => `/purchases/receipts/${r.id}`}
        exportPath="/purchases/receipts"
        exportPermission="purchasing.receipt.export"
        emptyState={{ title: t('receipts.empty'), description: t('receipts.emptyHint') }}
      />
    </>
  );
}
