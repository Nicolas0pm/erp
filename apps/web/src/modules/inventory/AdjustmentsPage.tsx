import { Button, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { adjustmentsApi } from '@/api/manual/client';
import type { AdjustmentListItem } from '@/api/manual/types';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateText } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { useWarehouseOptions } from '@/modules/masterdata/lookups';

export function AdjustmentsPage() {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const warehouses = useWarehouseOptions();
  const columns: DataTableColumn<AdjustmentListItem>[] = [
    { id: 'number', header: t('list.number'), meta: { sortKey: 'number' }, cell: ({ row }) => <Text fw={500}>{row.original.number ?? t('list.noNumber')}</Text> },
    { id: 'date', header: t('list.date'), meta: { sortKey: 'date', type: 'date' }, cell: ({ row }) => <DateText value={row.original.date} /> },
    { id: 'warehouse', header: t('inventory.warehouse'), cell: ({ row }) => row.original.warehouse.name },
    { id: 'reason', header: t('adjustments.reason'), meta: { minWidth: 220 }, cell: ({ row }) => <Text truncate maw={320} title={row.original.reason}>{row.original.reason}</Text> },
    { id: 'status', header: t('list.status'), cell: ({ row }) => <DocStatusBadge status={row.original.status} /> },
    { id: 'lines', header: t('adjustments.lineCount'), meta: { type: 'qty' }, cell: ({ row }) => row.original.lines_count },
  ];
  return (
    <>
      <PageHeader
        title={t('adjustments.title')}
        breadcrumbs={[{ label: tc('nav.groups.inventory') }, { label: t('adjustments.title') }]}
        actions={can('inventory.adjustment.create') ? <Button component={Link} to="/inventory/adjustments/new" leftSection={<IconPlus size={16} aria-hidden />}>{t('adjustments.new')}</Button> : undefined}
      />
      <DataTable<AdjustmentListItem>
        queryKey="adjustments"
        caption={t('adjustments.title')}
        columns={columns}
        fetcher={(p) => adjustmentsApi.list(p)}
        hideSearch
        filters={[
          { key: 'status', label: t('list.status'), type: 'select', options: ['draft', 'confirmed', 'cancelled'].map((s) => ({ value: s, label: tc(`status.${s}`) })) },
          ...(warehouses.length > 1 ? [{ key: 'warehouse_id', label: t('inventory.warehouse'), type: 'select' as const, options: warehouses }] : []),
        ]}
        rowHref={(r) => `/inventory/adjustments/${r.id}`}
        exportPath="/inventory/adjustments"
        exportPermission="inventory.adjustment.export"
        emptyState={{ title: t('adjustments.empty'), description: t('adjustments.emptyHint'), action: can('inventory.adjustment.create') ? <Button component={Link} to="/inventory/adjustments/new">{t('adjustments.new')}</Button> : undefined }}
      />
    </>
  );
}
