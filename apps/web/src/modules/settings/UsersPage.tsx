import { Button, Text } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconPlus } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { rolesApi, usersApi } from '@/api/endpoints';
import type { UserOut } from '@/api/types';
import { useSession } from '@/app/session-context';
import { DataTable, type BulkAction, type DataTableColumn, type FilterDef } from '@/shared/components/DataTable';
import { DateText } from '@/shared/components/ValueText';
import { PageHeader } from '@/shared/components/PageHeader';
import { PermissionGate } from '@/shared/components/PermissionGate';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { runBatch } from '@/shared/lib/batch';
import { errorMessage } from '@/shared/lib/errors';

export function userStatus(u: Pick<UserOut, 'is_active' | 'locked_until'>, now = Date.now()): 'active' | 'inactive' | 'locked' {
  if (!u.is_active) return 'inactive';
  if (u.locked_until && Date.parse(u.locked_until) > now) return 'locked';
  return 'active';
}

export function UsersPage() {
  const { t } = useTranslation('settings');
  const { t: tc } = useTranslation();
  const { me } = useSession();
  const { can } = usePermissions();
  const qc = useQueryClient();
  const roles = useQuery({ queryKey: ['roles', 'all'], queryFn: rolesApi.list, enabled: can('core.role.view') });

  const filters: FilterDef[] = [
    { key: 'is_active', label: t('users.active'), type: 'select', default: 'true', options: [{ value: 'true', label: tc('common.yes') }, { value: 'false', label: tc('common.no') }] },
    ...(roles.data ? [{ key: 'role_id', label: t('users.role'), type: 'select' as const, options: roles.data.map((r) => ({ value: r.id, label: r.name })) }] : []),
  ];

  const columns: DataTableColumn<UserOut>[] = [
    { id: 'name', header: t('users.name'), meta: { sortKey: 'name' }, cell: ({ row }) => <Text fw={500}>{row.original.name}</Text> },
    { id: 'email', header: t('users.email'), meta: { sortKey: 'email' }, cell: ({ row }) => row.original.email },
    {
      id: 'roles',
      header: t('users.roles'),
      cell: ({ row }) => row.original.assignments.find((a) => a.company_id === me.active_company.id)?.roles.map((r) => r.name).join(', ') ?? '',
    },
    { id: 'last_login', header: t('users.lastLogin'), meta: { sortKey: 'last_login_at', type: 'date' }, cell: ({ row }) => <DateText value={row.original.last_login_at} withTime /> },
    { id: 'status', header: t('users.status'), cell: ({ row }) => { const s = userStatus(row.original); return <StatusBadge code={s} label={t(`users.statuses.${s}`)} />; } },
  ];

  const bulk = (activate: boolean): BulkAction<UserOut> => ({
    key: activate ? 'activate' : 'deactivate',
    label: activate ? t('users.activate') : t('users.deactivate'),
    visible: can('core.user.edit'),
    onClick: async (rows) => {
      const targets = rows.filter((u) => u.id !== me.user.id && u.is_active !== activate);
      const res = await runBatch(targets, (u) => (activate ? usersApi.activate(u.id, u.version) : usersApi.deactivate(u.id, u.version)));
      await qc.invalidateQueries({ queryKey: ['users'] });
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
        title={t('users.title')}
        breadcrumbs={[{ label: tc('nav.groups.settings') }, { label: t('users.title') }]}
        actions={<PermissionGate perm="core.user.create"><Button component={Link} to="/settings/users/new" leftSection={<IconPlus size={16} aria-hidden />}>{t('users.new')}</Button></PermissionGate>}
      />
      <DataTable<UserOut>
        queryKey="users"
        caption={t('users.title')}
        columns={columns}
        fetcher={(p, signal) => { void signal; return usersApi.list(p); }}
        filters={filters}
        searchPlaceholder={t('users.searchPlaceholder')}
        rowHref={(u) => `/settings/users/${u.id}`}
        selectable
        bulkActions={[bulk(true), bulk(false)]}
        exportPath="/users"
        exportPermission="core.user.export"
        emptyState={{ title: t('users.empty') }}
      />
    </>
  );
}
