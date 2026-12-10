import { Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { deliveriesApi, type DeliveryListItem } from '@/api/manual/sales';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateText } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';

/** Listado de albaranes: se crean siempre desde un pedido confirmado. */
export function DeliveriesPage() {
  const { t } = useTranslation('sales');
  const { t: tc } = useTranslation();
  const columns: DataTableColumn<DeliveryListItem>[] = [
    { id: 'number', header: t('list.number'), meta: { sortKey: 'number' }, cell: ({ row }) => <Text fw={500}>{row.original.number}</Text> },
    { id: 'date', header: t('list.date'), meta: { sortKey: 'date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.date} /> },
    { id: 'customer', header: t('list.customer'), cell: ({ row }) => row.original.partner_name },
    { id: 'order', header: t('deliveries.order'), cell: ({ row }) => row.original.order_number },
    { id: 'warehouse', header: t('deliveries.warehouse'), cell: ({ row }) => row.original.warehouse.name },
    { id: 'status', header: t('list.status'), cell: ({ row }) => <DocStatusBadge status={row.original.status} /> },
  ];
  return (
    <>
      <PageHeader title={t('deliveries.title')} description={t('deliveries.description')} breadcrumbs={[{ label: tc('nav.groups.sales') }, { label: t('deliveries.title') }]} />
      <DataTable<DeliveryListItem>
        queryKey="sales-deliveries"
        caption={t('deliveries.title')}
        columns={columns}
        fetcher={(p) => deliveriesApi.list(p)}
        searchPlaceholder={t('deliveries.search')}
        filters={[{ key: 'status', label: t('list.status'), type: 'select', options: ['draft', 'validated', 'cancelled'].map((s) => ({ value: s, label: tc(`status.${s}`) })) }]}
        rowHref={(r) => `/sales/deliveries/${r.id}`}
        exportPath="/sales/deliveries"
        exportPermission="sales.delivery.export"
        emptyState={{ title: t('deliveries.empty'), description: t('deliveries.emptyHint') }}
      />
    </>
  );
}
