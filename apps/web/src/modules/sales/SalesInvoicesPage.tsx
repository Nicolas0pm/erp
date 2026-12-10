import { Button, Text } from '@mantine/core';
import { IconClock, IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { salesInvoicesApi, type SalesInvoiceListItem } from '@/api/manual/sales';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateText, Money } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { usePermissions } from '@/shared/hooks/usePermissions';

export function SalesInvoicesPage() {
  const { t } = useTranslation('sales');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const columns: DataTableColumn<SalesInvoiceListItem>[] = [
    { id: 'number', header: t('list.number'), meta: { sortKey: 'number' }, cell: ({ row }) => <Text fw={500}>{row.original.number ?? t('invoices.draftNumber')}</Text> },
    { id: 'type', header: t('invoices.type'), cell: ({ row }) => t(`invoices.types.${row.original.type}`) },
    { id: 'date', header: t('list.date'), meta: { sortKey: 'date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.date} /> },
    { id: 'customer', header: t('list.customer'), cell: ({ row }) => row.original.partner.name },
    { id: 'due', header: t('invoices.due'), meta: { sortKey: 'due_date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.due_date} /> },
    {
      id: 'status', header: t('list.status'),
      cell: ({ row }) => (
        <>
          <DocStatusBadge status={row.original.status} />{' '}
          {row.original.status === 'confirmed' && <DocStatusBadge status={row.original.payment_status} />}
          {row.original.payment_status === 'overdue' && <IconClock size={14} aria-hidden style={{ verticalAlign: 'middle' }} />}
        </>
      ),
    },
    { id: 'total', header: t('list.total'), meta: { sortKey: 'total', type: 'money' }, cell: ({ row }) => <Money value={row.original.total} currency={row.original.currency_code} /> },
    { id: 'residual', header: t('invoices.residual'), meta: { type: 'money' }, cell: ({ row }) => <Money value={row.original.amount_residual} /> },
    { id: 'seller', header: t('list.salesperson'), meta: { defaultHidden: true }, cell: ({ row }) => row.original.salesperson?.name ?? '' },
  ];
  return (
    <>
      <PageHeader
        title={t('invoices.title')}
        breadcrumbs={[{ label: tc('nav.groups.sales') }, { label: t('invoices.title') }]}
        actions={can('sales.invoice.create') ? <Button component={Link} to="/sales/invoices/new" leftSection={<IconPlus size={16} aria-hidden />}>{t('invoices.new')}</Button> : undefined}
      />
      <DataTable<SalesInvoiceListItem>
        queryKey="sales-invoices"
        caption={t('invoices.title')}
        columns={columns}
        fetcher={(p) => salesInvoicesApi.list(p)}
        searchPlaceholder={t('invoices.search')}
        filters={[
          { key: 'type', label: t('invoices.type'), type: 'select', options: ['invoice', 'credit_note'].map((s) => ({ value: s, label: t(`invoices.types.${s}`) })) },
          { key: 'status', label: t('list.status'), type: 'select', options: ['draft', 'confirmed', 'cancelled'].map((s) => ({ value: s, label: tc(`status.${s}`) })) },
          { key: 'payment_status', label: t('invoices.paymentStatus'), type: 'select', options: ['pending', 'partial', 'paid', 'overdue'].map((s) => ({ value: s, label: tc(`status.${s}`) })) },
        ]}
        rowHref={(r) => `/sales/invoices/${r.id}`}
        exportPath="/sales/invoices"
        exportPermission="sales.invoice.export"
        emptyState={{ title: t('invoices.empty'), description: t('invoices.emptyHint'), action: can('sales.invoice.create') ? <Button component={Link} to="/sales/invoices/new">{t('invoices.new')}</Button> : undefined }}
      />
    </>
  );
}
