import { Button, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { quotesApi, type QuoteListItem } from '@/api/manual/sales';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateText, Money } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { usePermissions } from '@/shared/hooks/usePermissions';

export function QuotesPage() {
  const { t } = useTranslation('sales');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const columns: DataTableColumn<QuoteListItem>[] = [
    { id: 'number', header: t('list.number'), meta: { sortKey: 'number' }, cell: ({ row }) => <Text fw={500}>{row.original.number ?? t('list.noNumber')}</Text> },
    { id: 'date', header: t('list.date'), meta: { sortKey: 'date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.date} /> },
    { id: 'customer', header: t('list.customer'), cell: ({ row }) => row.original.partner.name },
    { id: 'valid', header: t('quotes.validUntil'), meta: { sortKey: 'valid_until', type: 'date' }, cell: ({ row }) => <DateText value={row.original.valid_until} /> },
    { id: 'status', header: t('list.status'), cell: ({ row }) => <DocStatusBadge status={row.original.effective_status || row.original.status} /> },
    { id: 'total', header: t('list.total'), meta: { sortKey: 'total', type: 'money' }, cell: ({ row }) => <Money value={row.original.total} currency={row.original.currency_code} /> },
    { id: 'seller', header: t('list.salesperson'), cell: ({ row }) => row.original.salesperson?.name ?? '' },
  ];
  return (
    <>
      <PageHeader
        title={t('quotes.title')}
        breadcrumbs={[{ label: tc('nav.groups.sales') }, { label: t('quotes.title') }]}
        actions={can('sales.quote.create') ? <Button component={Link} to="/sales/quotes/new" leftSection={<IconPlus size={16} aria-hidden />}>{t('quotes.new')}</Button> : undefined}
      />
      <DataTable<QuoteListItem>
        queryKey="sales-quotes"
        caption={t('quotes.title')}
        columns={columns}
        fetcher={(p) => quotesApi.list(p)}
        searchPlaceholder={t('quotes.search')}
        filters={[{ key: 'status', label: t('list.status'), type: 'select', options: ['draft', 'sent', 'accepted', 'rejected', 'expired', 'cancelled'].map((s) => ({ value: s, label: tc(`status.${s}`) })) }]}
        rowHref={(r) => `/sales/quotes/${r.id}`}
        exportPath="/sales/quotes"
        exportPermission="sales.quote.export"
        emptyState={{ title: t('quotes.empty'), description: t('quotes.emptyHint'), action: can('sales.quote.create') ? <Button component={Link} to="/sales/quotes/new">{t('quotes.new')}</Button> : undefined }}
      />
    </>
  );
}
