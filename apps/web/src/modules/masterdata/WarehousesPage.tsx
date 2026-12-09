import { z } from 'zod';
import { useTranslation } from 'react-i18next';
import { warehousesApi } from '@/api/endpoints';
import type { WarehouseOut } from '@/api/types';
import { MasterCrudPage } from '@/shared/components/MasterCrudPage';
import { CheckboxField, TextField } from '@/shared/components/fields';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { useActionMutation } from '@/shared/hooks/useActionMutation';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { requiredText } from '@/shared/lib/forms';

const schema = z.object({ code: requiredText(20), name: requiredText(120), allow_negative_stock: z.boolean() });
type Values = z.infer<typeof schema>;

export function WarehousesPage() {
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const confirm = useConfirm();
  const deactivate = useActionMutation({
    mutationFn: (r: WarehouseOut) => warehousesApi.deactivate(r.id, r.version),
    invalidate: ['master-warehouses', 'lookups'], successMessage: tc('actions.saved'),
  });
  return (
    <MasterCrudPage<WarehouseOut, Values>
      title={t('warehouses.title')}
      breadcrumbs={[{ label: tc('nav.groups.inventory') }, { label: t('warehouses.title') }]}
      queryKey="master-warehouses"
      alsoInvalidate={['lookups']}
      caption={t('warehouses.title')}
      load={() => warehousesApi.list()}
      local={{ searchText: (r) => `${r.code} ${r.name}`, sorters: { code: (r) => r.code, name: (r) => r.name }, filters: { is_active: (r, v) => String(r.is_active) === v } }}
      filters={[{ key: 'is_active', label: t('common.active'), type: 'select', default: 'true', options: [{ value: 'true', label: tc('common.yes') }, { value: 'false', label: tc('common.no') }] }]}
      columns={[
        { id: 'code', header: t('warehouses.code'), meta: { sortKey: 'code' }, cell: ({ row }) => row.original.code },
        { id: 'name', header: t('warehouses.name'), meta: { sortKey: 'name' }, cell: ({ row }) => row.original.name },
        { id: 'neg', header: t('warehouses.allowNegative'), cell: ({ row }) => (row.original.allow_negative_stock ? tc('common.yes') : tc('common.no')) },
        { id: 'status', header: t('common.status'), cell: ({ row }) => <StatusBadge code={row.original.is_active ? 'active' : 'inactive'} /> },
      ]}
      createPermission="inventory.warehouse.create"
      editPermission="inventory.warehouse.edit"
      newLabel={t('warehouses.new')}
      drawerTitle={(r) => (r ? r.name : t('warehouses.new'))}
      schema={schema}
      initialValues={(r) => ({ code: r?.code ?? '', name: r?.name ?? '', allow_negative_stock: r?.allow_negative_stock ?? false })}
      save={(v, r) => {
        const body = { code: v.code.trim(), name: v.name.trim(), allow_negative_stock: v.allow_negative_stock };
        return r ? warehousesApi.update(r.id, { ...body, version: r.version }) : warehousesApi.create(body);
      }}
      fields={() => (
        <>
          <TextField<Values> name="code" label={t('warehouses.code')} required />
          <TextField<Values> name="name" label={t('warehouses.name')} required />
          <CheckboxField<Values> name="allow_negative_stock" label={t('warehouses.allowNegative')} description={t('warehouses.allowNegativeHint')} />
        </>
      )}
      rowMenu={(r) => [
        {
          key: 'deactivate', label: t('common.deactivate'), hidden: !r.is_active || !can('inventory.warehouse.edit'),
          onClick: async () => { if (await confirm({ title: t('common.deactivateTitle', { name: r.name }), message: t('warehouses.deactivateMessage'), confirmLabel: t('common.deactivate'), danger: true })) deactivate.mutate(r); },
        },
      ]}
    />
  );
}
