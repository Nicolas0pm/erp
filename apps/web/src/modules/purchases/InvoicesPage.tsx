import { Button, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { supplierInvoicesApi } from '@/api/docs';
import type { SupplierInvoiceListItem } from '@/api/docs';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateText, Money } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { usePermissions } from '@/shared/hooks/usePermissions';

export function InvoicesPage() {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const columns: DataTableColumn<SupplierInvoiceListItem>[] = [
    { id: 'number', header: t('invoices.internalNumber'), meta: { sortKey: 'number' }, cell: ({ row }) => <Text fw={500}>{row.original.number ?? t('list.noNumber')}</Text> },
    { id: 'supplierNumber', header: t('invoices.supplierNumber'), cell: ({ row }) => row.original.supplier_invoice_number ?? '' },
    { id: 'date', header: t('list.date'), meta: { sortKey: 'date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.date} /> },
    { id: 'supplier', header: t('orders.supplier'), cell: ({ row }) => row.original.partner?.name ?? '' },
    { id: 'due', header: t('invoices.due'), meta: { sortKey: 'due_date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.due_date} /> },
    { id: 'status', header: t('list.status'), cell: ({ row }) => <DocStatusBadge status={row.original.status} /> },
    { id: 'payment', header: t('invoices.paymentStatus'), cell: ({ row }) => (row.original.payment_status ? <DocStatusBadge status={row.original.payment_status} /> : null) },
    { id: 'total', header: t('list.total'), meta: { sortKey: 'total', type: 'money' }, cell: ({ row }) => (row.original.total ? <Money value={row.original.total} currency={row.original.currency_code} /> : null) },
    { id: 'residual', header: t('invoices.residual'), meta: { type: 'money', defaultHidden: true }, cell: ({ row }) => (row.original.amount_residual ? <Money value={row.original.amount_residual} currency={row.original.currency_code} /> : null) },
  ];
  return (
    <>
      <PageHeader
        title={t('invoices.title')}
        breadcrumbs={[{ label: tc('nav.groups.purchases') }, { label: t('invoices.title') }]}
        actions={can('purchasing.invoice.create') ? <Button component={Link} to="/purchases/invoices/new" leftSection={<IconPlus size={16} aria-hidden />}>{t('invoices.new')}</Button> : undefined}
      />
      <DataTable<SupplierInvoiceListItem>
        queryKey="supplier-invoices"
        caption={t('invoices.title')}
        columns={columns}
        fetcher={(p) => supplierInvoicesApi.list(p)}
        searchPlaceholder={t('invoices.search')}
        filters={[
          { key: 'status', label: t('list.status'), type: 'select', options: ['draft', 'confirmed', 'cancelled'].map((s) => ({ value: s, label: tc(`status.${s}`) })) },
          { key: 'payment_status', label: t('invoices.paymentStatus'), type: 'select', options: ['pending', 'partial', 'paid', 'overdue'].map((s) => ({ value: s, label: tc(`status.${s}`) })) },
        ]}
        rowHref={(r) => `/purchases/invoices/${r.id}`}
        exportPath="/purchases/invoices"
        exportPermission="purchasing.invoice.export"
        emptyState={{ title: t('invoices.empty'), description: t('invoices.emptyHint'), action: can('purchasing.invoice.create') ? <Button component={Link} to="/purchases/invoices/new">{t('invoices.new')}</Button> : undefined }}
      />
    </>
  );
}
