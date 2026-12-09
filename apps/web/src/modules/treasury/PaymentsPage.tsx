import { Button, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { paymentsApi } from '@/api/manual/client';
import type { PaymentListItem } from '@/api/manual/types';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateText, Money } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { usePaymentMethodOptions } from '@/modules/masterdata/lookups';

/** Cobros y pagos (F1 mínimo). Por defecto muestra los pagos a proveedor (direction=outbound). */
export function PaymentsPage() {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const methods = usePaymentMethodOptions();
  const canCreate = can(['treasury.payment.create', 'treasury.payment.create_outbound']);
  const columns: DataTableColumn<PaymentListItem>[] = [
    { id: 'number', header: t('list.number'), meta: { sortKey: 'number' }, cell: ({ row }) => <Text fw={500}>{row.original.number ?? t('list.noNumber')}</Text> },
    { id: 'date', header: t('list.date'), meta: { sortKey: 'date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.date} /> },
    { id: 'direction', header: t('payments.direction'), cell: ({ row }) => t(`payments.directions.${row.original.direction}`) },
    { id: 'partner', header: t('payments.partner'), cell: ({ row }) => row.original.partner.name },
    { id: 'method', header: t('payments.method'), cell: ({ row }) => row.original.payment_method?.name ?? '' },
    { id: 'status', header: t('list.status'), cell: ({ row }) => <DocStatusBadge status={row.original.status} /> },
    { id: 'amount', header: t('payments.amount'), meta: { sortKey: 'amount', type: 'money' }, cell: ({ row }) => <Money value={row.original.amount} /> },
  ];
  return (
    <>
      <PageHeader
        title={t('payments.title')}
        breadcrumbs={[{ label: tc('nav.groups.purchases') }, { label: t('payments.title') }]}
        actions={canCreate ? <Button component={Link} to="/treasury/payments/new?direction=outbound" leftSection={<IconPlus size={16} aria-hidden />}>{t('payments.new')}</Button> : undefined}
      />
      <DataTable<PaymentListItem>
        queryKey="payments"
        caption={t('payments.title')}
        columns={columns}
        fetcher={(p) => paymentsApi.list(p)}
        searchPlaceholder={t('payments.search')}
        filters={[
          { key: 'direction', label: t('payments.direction'), type: 'select', default: 'outbound', options: ['outbound', 'inbound'].map((d) => ({ value: d, label: t(`payments.directions.${d}`) })) },
          { key: 'status', label: t('list.status'), type: 'select', options: ['posted', 'cancelled'].map((s) => ({ value: s, label: tc(`status.${s}`) })) },
          { key: 'method_id', label: t('payments.method'), type: 'select', options: methods },
        ]}
        rowHref={(r) => `/treasury/payments/${r.id}`}
        exportPath="/treasury/payments"
        exportPermission="treasury.payment.export"
        emptyState={{ title: t('payments.empty'), description: t('payments.emptyHint'), action: canCreate ? <Button component={Link} to="/treasury/payments/new?direction=outbound">{t('payments.new')}</Button> : undefined }}
      />
    </>
  );
}
