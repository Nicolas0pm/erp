import { ActionIcon, Button, Group, Paper, Stack, Tabs, Text } from '@mantine/core';
import { IconPlus, IconTrash } from '@tabler/icons-react';
import { useSearchParams } from 'react-router';
import { useFieldArray, useFormContext } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import { paymentMethodsApi, paymentTermsApi } from '@/api/endpoints';
import type { PaymentMethodKind, PaymentMethodOut, PaymentTermOut } from '@/api/types';
import { MasterCrudPage } from '@/shared/components/MasterCrudPage';
import { CheckboxField, DecimalField, SelectField, TextField } from '@/shared/components/fields';
import { PageHeader } from '@/shared/components/PageHeader';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { useActionMutation } from '@/shared/hooks/useActionMutation';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { decimalString, requiredText } from '@/shared/lib/forms';
import { sumDecimals } from '@/shared/lib/money';

const termSchema = z
  .object({
    name: requiredText(100),
    lines: z.array(z.object({ percent: decimalString({ required: true, min: '0', minExclusive: true, max: '100' }), days: z.string().regex(/^\d+$/, 'validation.integer'), end_of_month: z.boolean() })).min(1, 'validation.required'),
  })
  .refine((v) => v.lines.every((l) => /^\d+(\.\d+)?$/.test(l.percent)) && Number(sumDecimals(v.lines.map((l) => l.percent || '0'))) === 100, { path: ['lines'], message: 'validation.percentSum' });
type TermValues = z.infer<typeof termSchema>;

function TermLines({ readOnly }: { readOnly: boolean }) {
  const { t } = useTranslation('masters');
  const { control, formState: { errors }, watch } = useFormContext<TermValues>();
  const { fields, append, remove } = useFieldArray({ control, name: 'lines' });
  const total = sumDecimals(watch('lines').map((l) => (/^\d+(\.\d+)?$/.test(l.percent) ? l.percent : '0')));
  const rootError = errors.lines?.message ?? errors.lines?.root?.message;
  return (
    <Stack gap="sm">
      <Text fw={500} size="sm">{t('terms.lines')}</Text>
      {fields.map((f, i) => (
        <Paper key={f.id} p="sm" withBorder>
          <Group align="flex-end" wrap="nowrap">
            <DecimalField<TermValues> name={`lines.${i}.percent`} label={t('terms.percent')} decimals={2} />
            <TextField<TermValues> name={`lines.${i}.days`} label={t('terms.days')} inputMode="numeric" />
            <CheckboxField<TermValues> name={`lines.${i}.end_of_month`} label={t('terms.endOfMonth')} />
            {!readOnly && fields.length > 1 && <ActionIcon color="red" aria-label={t('terms.removeLine', { n: i + 1 })} onClick={() => remove(i)}><IconTrash size={16} /></ActionIcon>}
          </Group>
        </Paper>
      ))}
      <Group justify="space-between">
        {!readOnly && <Button variant="default" size="xs" leftSection={<IconPlus size={14} aria-hidden />} onClick={() => append({ percent: '', days: '30', end_of_month: false })}>{t('terms.addLine')}</Button>}
        <Text size="sm" role="status" c={Number(total) === 100 ? undefined : 'var(--erp-danger-fg)'}>{t('terms.total', { total })}</Text>
      </Group>
      {rootError && <Text size="sm" c="var(--erp-danger-fg)" role="alert">{rootError.startsWith('validation.') ? t(rootError, { ns: 'common' }) : rootError}</Text>}
    </Stack>
  );
}

function TermsTab() {
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const confirm = useConfirm();
  const remove = useActionMutation({ mutationFn: (r: PaymentTermOut) => paymentTermsApi.remove(r.id), invalidate: ['master-terms', 'lookups'], successMessage: tc('actions.deleted') });
  return (
    <MasterCrudPage<PaymentTermOut, TermValues>
      title={t('terms.title')}
      breadcrumbs={[]}
      embedded
      queryKey="master-terms"
      alsoInvalidate={['lookups']}
      caption={t('terms.title')}
      load={() => paymentTermsApi.list()}
      local={{ searchText: (r) => r.name, sorters: { name: (r) => r.name } }}
      columns={[
        { id: 'name', header: t('terms.name'), meta: { sortKey: 'name' }, cell: ({ row }) => row.original.name },
        { id: 'lines', header: t('terms.lines'), cell: ({ row }) => row.original.lines.map((l) => `${l.percent} % · ${l.days} ${t('terms.daysShort')}${l.end_of_month ? ' ' + t('terms.eomShort') : ''}`).join(' | ') },
      ]}
      createPermission="masterdata.payment_term.create"
      editPermission="masterdata.payment_term.edit"
      newLabel={t('terms.new')}
      drawerSize={560}
      drawerTitle={(r) => (r ? r.name : t('terms.new'))}
      schema={termSchema}
      initialValues={(r) => ({ name: r?.name ?? '', lines: r ? r.lines.map((l) => ({ percent: l.percent, days: String(l.days), end_of_month: l.end_of_month })) : [{ percent: '100.00', days: '30', end_of_month: false }] })}
      save={(v, r) => {
        const lines = v.lines.map((l) => ({ percent: l.percent, days: Number(l.days), end_of_month: l.end_of_month }));
        return r ? paymentTermsApi.update(r.id, { version: r.version, name: v.name.trim(), lines }) : paymentTermsApi.create({ name: v.name.trim(), lines });
      }}
      fields={(r) => (
        <>
          <TextField<TermValues> name="name" label={t('terms.name')} required />
          <TermLines readOnly={Boolean(r) && !can('masterdata.payment_term.edit')} />
        </>
      )}
      rowMenu={(r) => [
        {
          key: 'delete', label: tc('actions.delete'), color: 'red', hidden: !can('masterdata.payment_term.edit'),
          onClick: async () => { if (await confirm({ title: t('common.deleteTitle', { name: r.name }), message: t('terms.deleteMessage'), confirmLabel: tc('actions.delete'), danger: true })) remove.mutate(r); },
        },
      ]}
    />
  );
}

const KINDS: PaymentMethodKind[] = ['cash', 'transfer', 'card', 'promissory_note', 'other'];
const methodSchema = z.object({ name: requiredText(80), code: requiredText(30), kind: z.enum(['cash', 'transfer', 'card', 'promissory_note', 'other']) });
type MethodValues = z.infer<typeof methodSchema>;

function MethodsTab() {
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const confirm = useConfirm();
  const remove = useActionMutation({ mutationFn: (r: PaymentMethodOut) => paymentMethodsApi.remove(r.id), invalidate: ['master-methods', 'lookups'], successMessage: tc('actions.deleted') });
  return (
    <MasterCrudPage<PaymentMethodOut, MethodValues>
      title={t('methods.title')}
      breadcrumbs={[]}
      embedded
      queryKey="master-methods"
      alsoInvalidate={['lookups']}
      caption={t('methods.title')}
      load={() => paymentMethodsApi.list()}
      local={{ searchText: (r) => `${r.name} ${r.code}`, sorters: { name: (r) => r.name, code: (r) => r.code } }}
      columns={[
        { id: 'name', header: t('methods.name'), meta: { sortKey: 'name' }, cell: ({ row }) => row.original.name },
        { id: 'code', header: t('methods.code'), meta: { sortKey: 'code' }, cell: ({ row }) => row.original.code },
        { id: 'kind', header: t('methods.kind'), cell: ({ row }) => t(`methods.kinds.${row.original.kind}`) },
      ]}
      createPermission="masterdata.payment_method.create"
      editPermission="masterdata.payment_method.edit"
      newLabel={t('methods.new')}
      drawerTitle={(r) => (r ? r.name : t('methods.new'))}
      schema={methodSchema}
      initialValues={(r) => ({ name: r?.name ?? '', code: r?.code ?? '', kind: (r?.kind as PaymentMethodKind | undefined) ?? 'transfer' })}
      save={(v, r) => {
        const body = { name: v.name.trim(), code: v.code.trim(), kind: v.kind };
        return r ? paymentMethodsApi.update(r.id, { ...body, version: r.version }) : paymentMethodsApi.create(body);
      }}
      fields={() => (
        <>
          <TextField<MethodValues> name="name" label={t('methods.name')} required />
          <TextField<MethodValues> name="code" label={t('methods.code')} required />
          <SelectField<MethodValues> name="kind" label={t('methods.kind')} required data={KINDS.map((k) => ({ value: k, label: t(`methods.kinds.${k}`) }))} />
        </>
      )}
      rowMenu={(r) => [
        {
          key: 'delete', label: tc('actions.delete'), color: 'red', hidden: !can('masterdata.payment_method.edit'),
          onClick: async () => { if (await confirm({ title: t('common.deleteTitle', { name: r.name }), message: t('methods.deleteMessage'), confirmLabel: tc('actions.delete'), danger: true })) remove.mutate(r); },
        },
      ]}
    />
  );
}

export function PaymentTermsPage() {
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get('tab') ?? 'terms';
  return (
    <>
      <PageHeader title={t('terms.pageTitle')} breadcrumbs={[{ label: tc('nav.groups.masters') }, { label: t('terms.pageTitle') }]} />
      <Tabs value={tab} onChange={(v) => setSp({ tab: v ?? 'terms' }, { replace: true })}>
        <Tabs.List aria-label={t('terms.pageTitle')}>
          <Tabs.Tab value="terms">{t('terms.title')}</Tabs.Tab>
          {can('masterdata.payment_method.view') && <Tabs.Tab value="methods">{t('methods.title')}</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="terms" pt="md"><TermsTab /></Tabs.Panel>
        <Tabs.Panel value="methods" pt="md"><MethodsTab /></Tabs.Panel>
      </Tabs>
    </>
  );
}
