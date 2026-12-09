import { useQuery } from '@tanstack/react-query';
import { z } from 'zod';
import { useTranslation } from 'react-i18next';
import { categoriesApi } from '@/api/endpoints';
import type { CategoryOut } from '@/api/types';
import { MasterCrudPage } from '@/shared/components/MasterCrudPage';
import { SelectField, TextField } from '@/shared/components/fields';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { useActionMutation } from '@/shared/hooks/useActionMutation';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { requiredText } from '@/shared/lib/forms';

const schema = z.object({ name: requiredText(100), parent_id: z.string() });
type Values = z.infer<typeof schema>;

export function CategoriesPage() {
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const confirm = useConfirm();
  const remove = useActionMutation({ mutationFn: (r: CategoryOut) => categoriesApi.remove(r.id), invalidate: ['master-categories', 'lookups'], successMessage: tc('actions.deleted') });

  return (
    <MasterCrudPage<CategoryOut, Values>
      title={t('categories.title')}
      description={t('categories.description')}
      breadcrumbs={[{ label: tc('nav.groups.masters') }, { label: t('categories.title') }]}
      queryKey="master-categories"
      alsoInvalidate={['lookups']}
      caption={t('categories.title')}
      load={() => categoriesApi.list()}
      local={{ searchText: (r) => r.path, sorters: { path: (r) => r.path } }}
      columns={[
        {
          id: 'name', header: t('categories.name'), meta: { sortKey: 'path' },
          cell: ({ row }) => <span style={{ paddingLeft: row.original.depth * 20 }}>{row.original.depth > 0 ? '↳ ' : ''}{row.original.name}</span>,
        },
        { id: 'path', header: t('categories.path'), cell: ({ row }) => row.original.path },
      ]}
      createPermission="masterdata.product.create"
      editPermission="masterdata.product.edit"
      newLabel={t('categories.new')}
      drawerTitle={(r) => (r ? r.name : t('categories.new'))}
      schema={schema}
      initialValues={(r, preset) => ({ name: r?.name ?? '', parent_id: r?.parent_id ?? preset?.parent_id ?? '' })}
      save={(v, r) => {
        const parent = v.parent_id || null;
        return r ? categoriesApi.update(r.id, { version: r.version, name: v.name.trim(), parent_id: parent }) : categoriesApi.create({ name: v.name.trim(), parent_id: parent });
      }}
      fields={(r) => <CategoryFields editing={r} />}
      rowMenu={(r, ctx) => [
        { key: 'sub', label: t('categories.addChild'), hidden: !can('masterdata.product.create'), onClick: () => ctx.openCreate({ parent_id: r.id }) },
        {
          key: 'delete', label: tc('actions.delete'), color: 'red', hidden: !can('masterdata.product.edit'),
          onClick: async () => { if (await confirm({ title: t('categories.deleteTitle', { name: r.name }), message: t('categories.deleteMessage'), confirmLabel: tc('actions.delete'), danger: true })) remove.mutate(r); },
        },
      ]}
    />
  );
}


function CategoryFields({ editing }: { editing: CategoryOut | null }) {
  const { t } = useTranslation('masters');
  const all = useQuery({ queryKey: ['master-categories', 'options'], queryFn: categoriesApi.list });
  // Un nodo no puede colgar de sí mismo ni de sus descendientes (CATEGORY_CYCLE en servidor).
  const options = (all.data ?? [])
    .filter((c) => !editing || (c.id !== editing.id && !c.path.startsWith(`${editing.path} >`)))
    .map((c) => ({ value: c.id, label: c.path }));
  return (
    <>
      <TextField<Values> name="name" label={t('categories.name')} required />
      <SelectField<Values> name="parent_id" label={t('categories.parent')} clearable searchable data={options} description={t('categories.parentHint')} />
    </>
  );
}
