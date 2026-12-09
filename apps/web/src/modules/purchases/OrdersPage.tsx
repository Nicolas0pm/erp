import { Button, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { ordersApi } from '@/api/docs';
import type { PurchaseOrderListItem } from '@/api/docs';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateText, Money } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { usePermissions } from '@/shared/hooks/usePermissions';

const STATUSES = ['draft', 'confirmed', 'received_partial', 'received', 'closed', 'cancelled'];

export function OrdersPage() {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const columns: DataTableColumn<PurchaseOrderListItem>[] = [
    { id: 'number', header: t('list.number'), meta: { sortKey: 'number' }, cell: ({ row }) => <Text fw={500}>{row.original.number ?? t('list.noNumber')}</Text> },
    { id: 'date', header: t('list.date'), meta: { sortKey: 'date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.date} /> },
    { id: 'supplier', header: t('orders.supplier'), cell: ({ row }) => row.original.partner?.name ?? '' },
    { id: 'expected', header: t('orders.expected'), meta: { sortKey: 'expected_date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.expected_date} /> },
    { id: 'status', header: t('list.status'), cell: ({ row }) => <DocStatusBadge status={row.original.status} /> },
    { id: 'receipt', header: t('orders.receipt'), cell: ({ row }) => (row.original.receipt_status ? <DocStatusBadge status={row.original.receipt_status} /> : null) },
    { id: 'invoice', header: t('orders.invoice'), cell: ({ row }) => (row.original.invoice_status ? <DocStatusBadge status={row.original.invoice_status} /> : null) },
    { id: 'total', header: t('list.total'), meta: { sortKey: 'total', type: 'money' }, cell: ({ row }) => (row.original.total ? <Money value={row.original.total} currency={row.original.currency_code} /> : null) },
  ];
  return (
    <>
      <PageHeader
        title={t('orders.title')}
        breadcrumbs={[{ label: tc('nav.groups.purchases') }, { label: t('orders.title') }]}
        actions={can('purchasing.order.create') ? <Button component={Link} to="/purchases/orders/new" leftSection={<IconPlus size={16} aria-hidden />}>{t('orders.new')}</Button> : undefined}
      />
      <DataTable<PurchaseOrderListItem>
        queryKey="purchase-orders"
        caption={t('orders.title')}
        columns={columns}
        fetcher={(p) => ordersApi.list(p)}
        searchPlaceholder={t('orders.search')}
        filters={[{ key: 'status', label: t('list.status'), type: 'select', options: STATUSES.map((s) => ({ value: s, label: tc(`status.${s}`) })) }]}
        rowHref={(r) => `/purchases/orders/${r.id}`}
        exportPath="/purchases/orders"
        exportPermission="purchasing.order.export"
        emptyState={{ title: t('orders.empty'), description: t('orders.emptyHint'), action: can('purchasing.order.create') ? <Button component={Link} to="/purchases/orders/new">{t('orders.new')}</Button> : undefined }}
      />
    </>
  );
}
