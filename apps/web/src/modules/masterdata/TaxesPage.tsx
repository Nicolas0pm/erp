import { z } from 'zod';
import { useTranslation } from 'react-i18next';
import { taxesApi } from '@/api/endpoints';
import type { TaxOut } from '@/api/types';
import { MasterCrudPage } from '@/shared/components/MasterCrudPage';
import { DateFormField, DecimalField, SelectField, TextField } from '@/shared/components/fields';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { DateText } from '@/shared/components/ValueText';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { useActionMutation } from '@/shared/hooks/useActionMutation';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { blankToNull, decimalString, optionalText, requiredText } from '@/shared/lib/forms';

const schema = z
  .object({
    name: requiredText(100), code: requiredText(30),
    rate: decimalString({ required: true, allowNegative: true, min: '-100', max: '100' }),
    scope: z.enum(['sale', 'purchase']), ledger_account_code: optionalText(30), valid_from: z.string(), valid_to: z.string(),
  })
  .refine((v) => !v.valid_from || !v.valid_to || v.valid_to >= v.valid_from, { path: ['valid_to'], message: 'validation.dateOrder' });
type Values = z.infer<typeof schema>;

export function TaxesPage() {
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const confirm = useConfirm();
  const toggle = useActionMutation({
    mutationFn: (r: TaxOut) => (r.is_active ? taxesApi.deactivate(r.id, r.version) : taxesApi.activate(r.id, r.version)),
    invalidate: ['master-taxes', 'lookups'], successMessage: tc('actions.saved'),
  });
  return (
    <MasterCrudPage<TaxOut, Values>
      title={t('taxes.title')}
      description={t('taxes.description')}
      breadcrumbs={[{ label: tc('nav.groups.masters') }, { label: t('taxes.title') }]}
      queryKey="master-taxes"
      alsoInvalidate={['lookups']}
      caption={t('taxes.title')}
      load={() => taxesApi.list()}
      local={{ searchText: (r) => `${r.name} ${r.code}`, sorters: { name: (r) => r.name, code: (r) => r.code, rate: (r) => Number(r.rate) }, filters: { is_active: (r, v) => String(r.is_active) === v, scope: (r, v) => r.scope === v } }}
      filters={[
        { key: 'scope', label: t('taxes.scope'), type: 'select', options: [{ value: 'sale', label: t('taxes.sale') }, { value: 'purchase', label: t('taxes.purchase') }] },
        { key: 'is_active', label: t('common.active'), type: 'select', default: 'true', options: [{ value: 'true', label: tc('common.yes') }, { value: 'false', label: tc('common.no') }] },
      ]}
      columns={[
        { id: 'name', header: t('taxes.name'), meta: { sortKey: 'name' }, cell: ({ row }) => row.original.name },
        { id: 'code', header: t('taxes.code'), meta: { sortKey: 'code' }, cell: ({ row }) => row.original.code },
        { id: 'rate', header: t('taxes.rate'), meta: { sortKey: 'rate', type: 'qty' }, cell: ({ row }) => `${row.original.rate} %` },
        { id: 'scope', header: t('taxes.scope'), cell: ({ row }) => t(`taxes.${row.original.scope}`) },
        { id: 'valid', header: t('taxes.validity'), cell: ({ row }) => <><DateText value={row.original.valid_from} />{row.original.valid_to ? ' → ' : ''}<DateText value={row.original.valid_to} /></> },
        { id: 'status', header: t('common.status'), cell: ({ row }) => <StatusBadge code={row.original.is_active ? 'active' : 'inactive'} /> },
      ]}
      createPermission="masterdata.tax.create"
      editPermission="masterdata.tax.edit"
      newLabel={t('taxes.new')}
      drawerTitle={(r) => (r ? r.name : t('taxes.new'))}
      schema={schema}
      initialValues={(r) => ({
        name: r?.name ?? '', code: r?.code ?? '', rate: r?.rate ?? '', scope: r?.scope ?? 'sale', ledger_account_code: r?.ledger_account_code ?? '',
        valid_from: r?.valid_from ?? '', valid_to: r?.valid_to ?? '',
      })}
      save={(v, r) => {
        const body = { name: v.name.trim(), code: v.code.trim(), rate: v.rate, scope: v.scope, ledger_account_code: blankToNull(v.ledger_account_code), valid_from: blankToNull(v.valid_from), valid_to: blankToNull(v.valid_to) };
        return r ? taxesApi.update(r.id, { ...body, version: r.version }) : taxesApi.create(body);
      }}
      fields={(r) => (
        <>
          <TextField<Values> name="name" label={t('taxes.name')} required />
          <TextField<Values> name="code" label={t('taxes.code')} required />
          <DecimalField<Values> name="rate" label={t('taxes.rate')} required decimals={4} allowNegative description={r ? t('taxes.rateLocked') : undefined} />
          <SelectField<Values> name="scope" label={t('taxes.scope')} required data={[{ value: 'sale', label: t('taxes.sale') }, { value: 'purchase', label: t('taxes.purchase') }]} />
          <TextField<Values> name="ledger_account_code" label={t('taxes.ledger')} />
          <DateFormField<Values> name="valid_from" label={t('taxes.validFrom')} />
          <DateFormField<Values> name="valid_to" label={t('taxes.validTo')} />
        </>
      )}
      rowMenu={(r) => [
        {
          key: 'toggle', label: r.is_active ? t('common.deactivate') : t('common.activate'), hidden: !can('masterdata.tax.edit'),
          onClick: async () => { if (!r.is_active || (await confirm({ title: t('common.deactivateTitle', { name: r.name }), message: t('taxes.deactivateMessage'), confirmLabel: t('common.deactivate'), danger: true }))) toggle.mutate(r); },
        },
      ]}
    />
  );
}
