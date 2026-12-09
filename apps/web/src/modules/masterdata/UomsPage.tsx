import { useState } from 'react';
import { Button, Modal } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { z } from 'zod';
import { useTranslation } from 'react-i18next';
import { uomsApi } from '@/api/endpoints';
import type { UomOut } from '@/api/types';
import { MasterCrudPage } from '@/shared/components/MasterCrudPage';
import { MasterForm } from '@/shared/components/MasterForm';
import { DecimalField, SelectField, TextField } from '@/shared/components/fields';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { useActionMutation } from '@/shared/hooks/useActionMutation';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { decimalString, requiredText } from '@/shared/lib/forms';

type UomRow = UomOut & { category_name: string };

const schema = z.object({
  category_id: z.string().min(1, 'validation.required'), code: requiredText(20), name: requiredText(80),
  ratio: decimalString({ required: true, min: '0', minExclusive: true }), rounding: decimalString({ required: true, min: '0', minExclusive: true }),
});
type Values = z.infer<typeof schema>;

const catSchema = z.object({ name: requiredText(80), code: requiredText(20), ref_name: requiredText(80), rounding: decimalString({ required: true, min: '0', minExclusive: true }) });
type CatValues = z.infer<typeof catSchema>;

export function UomsPage() {
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const confirm = useConfirm();
  const qc = useQueryClient();
  const [catOpen, setCatOpen] = useState(false);
  const cats = useQuery({ queryKey: ['master-uoms', 'categories'], queryFn: uomsApi.categories });
  const remove = useActionMutation({ mutationFn: (r: UomRow) => uomsApi.remove(r.id), invalidate: ['master-uoms', 'lookups'], successMessage: tc('actions.deleted') });
  const catOptions = (cats.data ?? []).map((c) => ({ value: c.id, label: c.name }));

  return (
    <>
      <MasterCrudPage<UomRow, Values>
        title={t('uoms.title')}
        description={t('uoms.description')}
        breadcrumbs={[{ label: tc('nav.groups.masters') }, { label: t('uoms.title') }]}
        queryKey="master-uoms"
        alsoInvalidate={['lookups']}
        caption={t('uoms.title')}
        load={async () => (await uomsApi.categories()).flatMap((c) => c.uoms.map((u) => ({ ...u, category_name: c.name })))}
        local={{ searchText: (r) => `${r.code} ${r.name} ${r.category_name}`, sorters: { code: (r) => r.code, name: (r) => r.name, category: (r) => r.category_name, ratio: (r) => Number(r.ratio) } }}
        columns={[
          { id: 'code', header: t('uoms.code'), meta: { sortKey: 'code' }, cell: ({ row }) => row.original.code },
          { id: 'name', header: t('uoms.name'), meta: { sortKey: 'name' }, cell: ({ row }) => row.original.name },
          { id: 'category', header: t('uoms.category'), meta: { sortKey: 'category' }, cell: ({ row }) => row.original.category_name },
          { id: 'ratio', header: t('uoms.ratio'), meta: { sortKey: 'ratio', type: 'qty' }, cell: ({ row }) => row.original.ratio },
          { id: 'rounding', header: t('uoms.rounding'), meta: { type: 'qty' }, cell: ({ row }) => row.original.rounding },
          { id: 'ref', header: t('uoms.reference'), cell: ({ row }) => (row.original.is_reference ? <StatusBadge code="confirmed" label={t('uoms.reference')} /> : '') },
        ]}
        createPermission="masterdata.uom.create"
        editPermission="masterdata.uom.edit"
        newLabel={t('uoms.new')}
        headerExtra={can('masterdata.uom.create') ? <Button variant="default" onClick={() => setCatOpen(true)}>{t('uoms.newCategory')}</Button> : undefined}
        drawerTitle={(r) => (r ? r.name : t('uoms.new'))}
        schema={schema}
        initialValues={(r) => ({ category_id: r?.category_id ?? '', code: r?.code ?? '', name: r?.name ?? '', ratio: r?.ratio ?? '1', rounding: r?.rounding ?? '1' })}
        save={(v, r) =>
          r
            ? uomsApi.update(r.id, { version: r.version, name: v.name.trim(), rounding: v.rounding, ...(r.is_reference ? {} : { ratio: v.ratio }) })
            : uomsApi.create({ category_id: v.category_id, code: v.code.trim(), name: v.name.trim(), ratio: v.ratio, rounding: v.rounding })
        }
        fields={(r) => (
          <>
            <SelectField<Values> name="category_id" label={t('uoms.category')} required data={catOptions} disabled={Boolean(r)} />
            <TextField<Values> name="code" label={t('uoms.code')} required disabled={Boolean(r)} />
            <TextField<Values> name="name" label={t('uoms.name')} required />
            <DecimalField<Values> name="ratio" label={t('uoms.ratio')} required decimals={6} disabled={r?.is_reference} description={t('uoms.ratioHint')} />
            <DecimalField<Values> name="rounding" label={t('uoms.rounding')} required decimals={6} description={t('uoms.roundingHint')} />
          </>
        )}
        rowMenu={(r) => [
          {
            key: 'delete', label: tc('actions.delete'), color: 'red', hidden: !can('masterdata.uom.edit') || r.is_reference,
            onClick: async () => { if (await confirm({ title: t('common.deleteTitle', { name: r.name }), message: t('uoms.deleteMessage'), confirmLabel: tc('actions.delete'), danger: true })) remove.mutate(r); },
          },
        ]}
      />
      <Modal opened={catOpen} onClose={() => setCatOpen(false)} title={t('uoms.newCategory')} trapFocus>
        <MasterForm<CatValues>
          layout="inline"
          schema={catSchema}
          defaultValues={{ name: '', code: '', ref_name: '', rounding: '1' }}
          onCancel={() => setCatOpen(false)}
          onSubmit={async (v) => {
            await uomsApi.createCategory({ name: v.name.trim(), reference_uom: { code: v.code.trim(), name: v.ref_name.trim(), rounding: v.rounding } });
            await qc.invalidateQueries({ queryKey: ['master-uoms'] });
            await qc.invalidateQueries({ queryKey: ['lookups'] });
            notifications.show({ color: 'green', message: tc('actions.saved') });
            setCatOpen(false);
          }}
        >
          <div style={{ display: 'grid', gap: 'var(--erp-sp-3)' }}>
            <TextField<CatValues> name="name" label={t('uoms.categoryName')} required />
            <TextField<CatValues> name="code" label={t('uoms.refCode')} required />
            <TextField<CatValues> name="ref_name" label={t('uoms.refName')} required />
            <DecimalField<CatValues> name="rounding" label={t('uoms.rounding')} required decimals={6} />
          </div>
        </MasterForm>
      </Modal>
    </>
  );
}
