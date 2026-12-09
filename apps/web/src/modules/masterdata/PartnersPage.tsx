import { Button, Text } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconPlus } from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { partnersApi, type PartnerKind } from '@/api/endpoints';
import type { PartnerListItem } from '@/api/types';
import { DataTable, type BulkAction, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { runBatch } from '@/shared/lib/batch';
import { errorMessage } from '@/shared/lib/errors';

export const partnerPerm = (kind: PartnerKind) => (kind === 'customers' ? 'masterdata.customer' : 'masterdata.supplier');

export function PartnersPage({ kind }: { kind: PartnerKind }) {
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const qc = useQueryClient();
  const api = partnersApi(kind);
  const perm = partnerPerm(kind);
  const base = `/masters/${kind}`;
  const title = t(`partners.${kind}.title`);

  const columns: DataTableColumn<PartnerListItem>[] = [
    { id: 'code', header: t('partners.code'), meta: { sortKey: 'code' }, cell: ({ row }) => row.original.code },
    { id: 'name', header: t('partners.name'), meta: { sortKey: 'name', minWidth: 220 }, cell: ({ row }) => <Text fw={500} truncate title={row.original.name}>{row.original.name}</Text> },
    { id: 'tax_id', header: t('partners.taxId'), meta: { sortKey: 'tax_id' }, cell: ({ row }) => row.original.tax_id ?? '' },
    { id: 'city', header: t('partners.city'), meta: { sortKey: 'city' }, cell: ({ row }) => row.original.city ?? '' },
    { id: 'email', header: t('partners.email'), cell: ({ row }) => row.original.email ?? '' },
    { id: 'phone', header: t('partners.phone'), meta: { defaultHidden: true }, cell: ({ row }) => row.original.phone ?? '' },
    { id: 'status', header: t('common.status'), cell: ({ row }) => <StatusBadge code={row.original.is_active ? 'active' : 'inactive'} /> },
  ];

  const bulk = (activate: boolean): BulkAction<PartnerListItem> => ({
    key: activate ? 'activate' : 'deactivate',
    label: activate ? t('common.activate') : t('common.deactivate'),
    visible: can(`${perm}.edit`),
    onClick: async (rows) => {
      const res = await runBatch(rows.filter((r) => r.is_active !== activate), async (r) => {
        const full = await api.get(r.id);
        return activate ? api.activate(r.id, full.version) : api.deactivate(r.id, full.version);
      });
      await qc.invalidateQueries({ queryKey: [`partners-${kind}`] });
      notifications.show({
        color: res.failed.length ? 'yellow' : 'green',
        title: tc('bulk.done', { ok: res.ok.length, failed: res.failed.length }),
        message: res.failed.map((f) => `${f.item.name}: ${errorMessage(tc, f.error)}`).join('\n') || undefined,
        autoClose: res.failed.length ? 10000 : 4000,
      });
    },
  });

  return (
    <>
      <PageHeader
        title={title}
        breadcrumbs={[{ label: tc('nav.groups.masters') }, { label: title }]}
        actions={can(`${perm}.create`) ? <Button component={Link} to={`${base}/new`} leftSection={<IconPlus size={16} aria-hidden />}>{t(`partners.${kind}.new`)}</Button> : undefined}
      />
      <DataTable<PartnerListItem>
        queryKey={`partners-${kind}`}
        caption={title}
        columns={columns}
        fetcher={(p) => api.list(p)}
        filters={[{ key: 'is_active', label: t('common.active'), type: 'select', default: 'true', options: [{ value: 'true', label: tc('common.yes') }, { value: 'false', label: tc('common.no') }] }]}
        searchPlaceholder={t('partners.searchPlaceholder')}
        rowHref={(r) => `${base}/${r.id}`}
        selectable
        bulkActions={[bulk(true), bulk(false)]}
        exportPath={api.exportPath}
        exportPermission={`${perm}.export`}
        emptyState={{
          title: t(`partners.${kind}.empty`),
          description: t('partners.emptyHint'),
          action: can(`${perm}.create`) ? <Button component={Link} to={`${base}/new`}>{t(`partners.${kind}.createFirst`)}</Button> : undefined,
        }}
      />
    </>
  );
}

export const CustomersPage = () => <PartnersPage kind="customers" />;
export const SuppliersPage = () => <PartnersPage kind="suppliers" />;
