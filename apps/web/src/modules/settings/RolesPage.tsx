import { useNavigate } from 'react-router';
import { Button, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { rolesApi } from '@/api/endpoints';
import type { RoleOut } from '@/api/types';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { PermissionGate } from '@/shared/components/PermissionGate';
import { useActionMutation } from '@/shared/hooks/useActionMutation';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { localPage } from '@/shared/lib/localList';
import { Menu, ActionIcon } from '@mantine/core';
import { IconDots } from '@tabler/icons-react';

export function RolesPage() {
  const { t } = useTranslation('settings');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const confirm = useConfirm();
  const { can } = usePermissions();
  const remove = useActionMutation({ mutationFn: (id: string) => rolesApi.remove(id), invalidate: ['roles'], successMessage: t('roles.deleted') });

  const columns: DataTableColumn<RoleOut>[] = [
    { id: 'name', header: t('roles.name'), meta: { sortKey: 'name' }, cell: ({ row }) => <Text fw={500}>{row.original.name}</Text> },
    { id: 'description', header: t('roles.description'), cell: ({ row }) => row.original.description ?? '' },
    { id: 'type', header: t('roles.type'), cell: ({ row }) => <StatusBadge code={row.original.is_system ? 'system' : 'custom'} label={row.original.is_system ? t('roles.system') : t('roles.custom')} /> },
    { id: 'users', header: t('roles.users'), meta: { sortKey: 'user_count', align: 'right', type: 'qty' }, cell: ({ row }) => row.original.user_count },
  ];

  return (
    <>
      <PageHeader
        title={t('roles.title')}
        breadcrumbs={[{ label: tc('nav.groups.settings') }, { label: t('roles.title') }]}
        actions={<PermissionGate perm="core.role.create"><Button component={Link} to="/settings/roles/new" leftSection={<IconPlus size={16} aria-hidden />}>{t('roles.new')}</Button></PermissionGate>}
      />
      <DataTable<RoleOut>
        queryKey="roles"
        caption={t('roles.title')}
        columns={columns}
        hideSearch
        fetcher={async (params) => localPage(await rolesApi.list(), params, { sorters: { name: (r) => r.name, user_count: (r) => r.user_count } })}
        rowHref={(r) => `/settings/roles/${r.id}`}
        rowActions={(r) => (
          <Menu position="bottom-end">
            <Menu.Target><ActionIcon aria-label={tc('table.rowMenu')}><IconDots size={18} /></ActionIcon></Menu.Target>
            <Menu.Dropdown>
              {can('core.role.create') && <Menu.Item onClick={() => void navigate(`/settings/roles/new?copy=${r.id}`)}>{t('roles.copy')}</Menu.Item>}
              {can('core.role.edit') && !r.is_system && r.user_count === 0 && (
                <Menu.Item
                  color="red"
                  onClick={async () => {
                    if (await confirm({ title: t('roles.deleteTitle'), message: t('roles.deleteMessage', { name: r.name }), confirmLabel: tc('actions.delete'), danger: true })) remove.mutate(r.id);
                  }}
                >
                  {tc('actions.delete')}
                </Menu.Item>
              )}
            </Menu.Dropdown>
          </Menu>
        )}
      />
    </>
  );
}
