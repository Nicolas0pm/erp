import { Button, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { salesOrdersApi, type SalesOrderListItem } from '@/api/manual/sales';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateText, Money } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { usePermissions } from '@/shared/hooks/usePermissions';

export function SalesOrdersPage() {
  const { t } = useTranslation('sales');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const columns: DataTableColumn<SalesOrderListItem>[] = [
    { id: 'number', header: t('list.number'), meta: { sortKey: 'number' }, cell: ({ row }) => <Text fw={500}>{row.original.number ?? t('list.noNumber')}</Text> },
    { id: 'date', header: t('list.date'), meta: { sortKey: 'date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.date} /> },
    { id: 'customer', header: t('list.customer'), cell: ({ row }) => row.original.partner.name },
    { id: 'promised', header: t('orders.promised'), meta: { sortKey: 'promised_date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.promised_date} /> },
    { id: 'status', header: t('list.status'), cell: ({ row }) => <DocStatusBadge status={row.original.status} /> },
    { id: 'delivery', header: t('orders.delivery'), cell: ({ row }) => <DocStatusBadge status={row.original.delivery_status} /> },
    { id: 'invoice', header: t('orders.invoicing'), cell: ({ row }) => <DocStatusBadge status={row.original.invoice_status} /> },
    { id: 'total', header: t('list.total'), meta: { sortKey: 'total', type: 'money' }, cell: ({ row }) => <Money value={row.original.total} currency={row.original.currency_code} /> },
  ];
  return (
    <>
      <PageHeader
        title={t('orders.title')}
        breadcrumbs={[{ label: tc('nav.groups.sales') }, { label: t('orders.title') }]}
        actions={can('sales.order.create') ? <Button component={Link} to="/sales/orders/new" leftSection={<IconPlus size={16} aria-hidden />}>{t('orders.new')}</Button> : undefined}
      />
      <DataTable<SalesOrderListItem>
        queryKey="sales-orders"
        caption={t('orders.title')}
        columns={columns}
        fetcher={(p) => salesOrdersApi.list(p)}
        searchPlaceholder={t('orders.search')}
        filters={[
          { key: 'status', label: t('list.status'), type: 'select', options: ['draft', 'confirmed', 'closed', 'cancelled'].map((s) => ({ value: s, label: tc(`status.${s}`) })) },
          { key: 'delivery_status', label: t('orders.delivery'), type: 'select', options: ['pending', 'partial', 'delivered'].map((s) => ({ value: s, label: tc(`status.${s}`) })) },
        ]}
        rowHref={(r) => `/sales/orders/${r.id}`}
        exportPath="/sales/orders"
        exportPermission="sales.order.export"
        emptyState={{ title: t('orders.empty'), description: t('orders.emptyHint'), action: can('sales.order.create') ? <Button component={Link} to="/sales/orders/new">{t('orders.new')}</Button> : undefined }}
      />
    </>
  );
}
