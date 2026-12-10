import { CustomerSummary } from '@/modules/sales/CustomerSummary';
import { useState } from 'react';
import { ActionIcon, Alert, Anchor, Badge, Button, Checkbox, Group, Menu, Paper, SimpleGrid, Stack, Tabs, Text } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconDots, IconPlus, IconTrash } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import { useFieldArray, useFormContext } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { partnersApi, taxIdCheck, type PartnerKind } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import type { TaxIdMatch } from '@/api/types';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { MasterForm, hasErrorsIn } from '@/shared/components/MasterForm';
import { PageHeader } from '@/shared/components/PageHeader';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { ErrorState, FormSkeleton } from '@/shared/components/states';
import { CheckboxField, MoneyField, SelectField, TextField, TextareaField } from '@/shared/components/fields';
import { DateText } from '@/shared/components/ValueText';
import { useActionMutation } from '@/shared/hooks/useActionMutation';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { errorMessage } from '@/shared/lib/errors';
import { formatIban } from '@/shared/lib/iban';
import { usePaymentMethodOptions, usePaymentTermOptions } from './lookups';
import { emptyPartner, partnerSchema, toPayload, toValues, type PartnerValues } from './partnerForm';
import { partnerPerm } from './PartnersPage';

type V = PartnerValues;

function Dot({ label }: { label: string }) {
  return <span role="img" aria-label={label} style={{ width: 8, height: 8, borderRadius: 4, background: 'var(--erp-danger)', display: 'inline-block', marginLeft: 6 }} />;
}

function ListError({ name }: { name: 'addresses' | 'contacts' | 'bank_accounts' }) {
  const { t } = useTranslation();
  const { formState: { errors } } = useFormContext<V>();
  const e = errors[name];
  const msg = e?.message ?? e?.root?.message;
  if (!msg) return null;
  return <Text size="sm" c="var(--erp-danger-fg)" role="alert">{msg.startsWith('validation.') ? t(msg) : msg}</Text>;
}

function AddressesTab() {
  const { t } = useTranslation('masters');
  const { control, setValue, getValues } = useFormContext<V>();
  const { fields, append, remove } = useFieldArray({ control, name: 'addresses' });
  const setDefault = (i: number, on: boolean) => {
    const type = getValues(`addresses.${i}.type`);
    getValues('addresses').forEach((a, j) => { if (j !== i && a.type === type && on) setValue(`addresses.${j}.is_default`, false, { shouldDirty: true }); });
    setValue(`addresses.${i}.is_default`, on, { shouldDirty: true });
  };
  return (
    <Stack gap="md">
      <ListError name="addresses" />
      {fields.map((f, i) => (
        <Paper key={f.id} p="md" component="section" aria-label={t('partners.addressN', { n: i + 1 })}>
          <Group justify="space-between" mb="sm">
            <Text fw={600}>{t('partners.addressN', { n: i + 1 })}</Text>
            <ActionIcon color="red" aria-label={t('partners.removeAddress', { n: i + 1 })} onClick={() => remove(i)} disabled={fields.length === 1}><IconTrash size={16} /></ActionIcon>
          </Group>
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <SelectField<V> name={`addresses.${i}.type`} label={t('partners.addrType')} required data={[{ value: 'billing', label: t('partners.billing') }, { value: 'delivery', label: t('partners.delivery') }]} />
            <TextField<V> name={`addresses.${i}.label`} label={t('partners.addrLabel')} />
            <TextField<V> name={`addresses.${i}.street`} label={t('company.street', { ns: 'settings' })} required />
            <TextField<V> name={`addresses.${i}.street2`} label={t('company.street2', { ns: 'settings' })} />
            <TextField<V> name={`addresses.${i}.postal_code`} label={t('company.postalCode', { ns: 'settings' })} required />
            <TextField<V> name={`addresses.${i}.city`} label={t('company.city', { ns: 'settings' })} required />
            <TextField<V> name={`addresses.${i}.province`} label={t('company.province', { ns: 'settings' })} />
            <TextField<V> name={`addresses.${i}.country_code`} label={t('company.country', { ns: 'settings' })} required maxLength={2} />
          </SimpleGrid>
          <Group mt="sm">
            <CheckboxFieldDefault index={i} onToggle={setDefault} />
          </Group>
        </Paper>
      ))}
      <Button variant="default" w="fit-content" leftSection={<IconPlus size={16} aria-hidden />} onClick={() => append({ type: 'delivery', label: '', is_default: false, street: '', street2: '', city: '', postal_code: '', province: '', country_code: 'ES' })}>
        {t('partners.addAddress')}
      </Button>
    </Stack>
  );
}

function CheckboxFieldDefault({ index, onToggle }: { index: number; onToggle: (i: number, on: boolean) => void }) {
  const { t } = useTranslation('masters');
  const { watch } = useFormContext<V>();
  return <Checkbox label={t('partners.principal')} checked={watch(`addresses.${index}.is_default`)} onChange={(e) => onToggle(index, e.currentTarget.checked)} />;
}

function ContactsTab() {
  const { t } = useTranslation('masters');
  const { control } = useFormContext<V>();
  const { fields, append, remove } = useFieldArray({ control, name: 'contacts' });
  return (
    <Stack gap="md">
      <ListError name="contacts" />
      {fields.length === 0 && <Text c="dimmed">{t('partners.noContacts')}</Text>}
      {fields.map((f, i) => (
        <Paper key={f.id} p="md" component="section" aria-label={t('partners.contactN', { n: i + 1 })}>
          <Group justify="space-between" mb="sm">
            <Text fw={600}>{t('partners.contactN', { n: i + 1 })}</Text>
            <ActionIcon color="red" aria-label={t('partners.removeContact', { n: i + 1 })} onClick={() => remove(i)}><IconTrash size={16} /></ActionIcon>
          </Group>
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <TextField<V> name={`contacts.${i}.name`} label={t('partners.contactName')} required />
            <TextField<V> name={`contacts.${i}.role`} label={t('partners.contactRole')} />
            <TextField<V> name={`contacts.${i}.email`} label={t('partners.email')} type="email" />
            <TextField<V> name={`contacts.${i}.phone`} label={t('partners.phone')} />
          </SimpleGrid>
          <CheckboxField<V> name={`contacts.${i}.is_primary`} label={t('partners.primaryContact')} />
        </Paper>
      ))}
      <Button variant="default" w="fit-content" leftSection={<IconPlus size={16} aria-hidden />} onClick={() => append({ name: '', role: '', email: '', phone: '', is_primary: false })}>{t('partners.addContact')}</Button>
    </Stack>
  );
}

function BanksSection() {
  const { t } = useTranslation('masters');
  const { control, watch } = useFormContext<V>();
  const { fields, append, remove } = useFieldArray({ control, name: 'bank_accounts' });
  return (
    <Stack gap="md">
      <Text fw={600}>{t('partners.banks')}</Text>
      <ListError name="bank_accounts" />
      {fields.map((f, i) => (
        <Paper key={f.id} p="md" component="section" aria-label={t('partners.bankN', { n: i + 1 })}>
          <Group justify="space-between" mb="sm">
            <Text fw={600}>{t('partners.bankN', { n: i + 1 })}</Text>
            <ActionIcon color="red" aria-label={t('partners.removeBank', { n: i + 1 })} onClick={() => remove(i)}><IconTrash size={16} /></ActionIcon>
          </Group>
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <TextField<V> name={`bank_accounts.${i}.iban`} label="IBAN" required description={watch(`bank_accounts.${i}.iban`) ? formatIban(watch(`bank_accounts.${i}.iban`)) : undefined} />
            <TextField<V> name={`bank_accounts.${i}.bic`} label="BIC" />
            <TextField<V> name={`bank_accounts.${i}.holder`} label={t('partners.holder')} />
          </SimpleGrid>
          <CheckboxField<V> name={`bank_accounts.${i}.is_default`} label={t('partners.principal')} />
        </Paper>
      ))}
      <Button variant="default" w="fit-content" leftSection={<IconPlus size={16} aria-hidden />} onClick={() => append({ iban: '', bic: '', holder: '', is_default: fields.length === 0 })}>{t('partners.addBank')}</Button>
    </Stack>
  );
}

function PartnerTabs({ kind, excludeId }: { kind: PartnerKind; excludeId?: string }) {
  const { t } = useTranslation('masters');
  const { can } = usePermissions();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get('tab') ?? 'general';
  const { formState: { errors }, getValues } = useFormContext<V>();
  const terms = usePaymentTermOptions();
  const methods = usePaymentMethodOptions();
  const [matches, setMatches] = useState<TaxIdMatch[]>([]);
  const customer = kind === 'customers';

  const checkTaxId = async (v: string) => {
    if (!v.trim() || !(can('masterdata.customer.view') || can('masterdata.supplier.view'))) return setMatches([]);
    try {
      setMatches((await taxIdCheck(v.trim(), excludeId)).matches);
    } catch {
      setMatches([]);
    }
  };
  const flagged = (fields: string[]) => hasErrorsIn(errors, fields);
  const label = (key: string, fields: string[]) => (
    <>{t(key)}{flagged(fields) && <Dot label={t('partners.tabHasErrors')} />}</>
  );

  return (
    <Tabs value={tab} onChange={(v) => setSp({ tab: v ?? 'general' }, { replace: true })} keepMounted>
      <Tabs.List aria-label={t('partners.sections')}>
        <Tabs.Tab value="general">{label('partners.tabs.general', ['code', 'name', 'trade_name', 'tax_id', 'email', 'phone', 'website', 'notes'])}</Tabs.Tab>
        <Tabs.Tab value="addresses">{label('partners.tabs.addresses', ['addresses'])}</Tabs.Tab>
        <Tabs.Tab value="contacts">{label('partners.tabs.contacts', ['contacts'])}</Tabs.Tab>
        <Tabs.Tab value="conditions">{label('partners.tabs.conditions', ['payment_term_id', 'payment_method_id', 'credit_limit', 'bank_accounts'])}</Tabs.Tab>
        {customer && excludeId && <Tabs.Tab value="documents">{t('partners.tabs.documents')}</Tabs.Tab>}
      </Tabs.List>
      <Tabs.Panel value="general" pt="md">
        <Stack gap="md">
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <TextField<V> name="code" label={t('partners.code')} description={t('partners.codeHint')} />
            <TextField<V> name="name" label={t('partners.legalName')} required />
            <TextField<V> name="trade_name" label={t('partners.tradeName')} />
            <TextField<V> name="tax_id" label={t('partners.taxId')} onBlurExtra={(v) => void checkTaxId(v)} />
          </SimpleGrid>
          {matches.length > 0 && (
            <Alert color="yellow" role="status" title={t('partners.dupTaxId')}>
              {matches.map((m) => (
                <div key={m.id}>
                  <Anchor component={Link} to={`/masters/${m.is_customer ? 'customers' : 'suppliers'}/${m.id}`}>{m.code} {m.name}</Anchor>
                </div>
              ))}
            </Alert>
          )}
          <SimpleGrid cols={{ base: 1, md: 3 }}>
            <TextField<V> name="email" label={t('partners.email')} type="email" />
            <TextField<V> name="phone" label={t('partners.phone')} />
            <TextField<V> name="website" label={t('partners.web')} />
          </SimpleGrid>
          <TextareaField<V> name="notes" label={t('partners.notes')} />
        </Stack>
      </Tabs.Panel>
      <Tabs.Panel value="addresses" pt="md"><AddressesTab /></Tabs.Panel>
      <Tabs.Panel value="contacts" pt="md"><ContactsTab /></Tabs.Panel>
      <Tabs.Panel value="conditions" pt="md">
        <Stack gap="lg">
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <SelectField<V> name="payment_term_id" label={t('partners.paymentTerm')} clearable data={terms} />
            <SelectField<V> name="payment_method_id" label={t('partners.paymentMethod')} clearable data={methods} />
            {customer && <MoneyField<V> name="credit_limit" label={t('partners.creditLimit')} />}
          </SimpleGrid>
          {!customer && <BanksSection />}
        </Stack>
      </Tabs.Panel>
      {customer && excludeId && (
        <Tabs.Panel value="documents" pt="md"><CustomerSummary customerId={excludeId} creditLimit={getValues('credit_limit') || null} /></Tabs.Panel>
      )}
    </Tabs>
  );
}

export function PartnerDetailPage({ kind }: { kind: PartnerKind }) {
  const { id } = useParams();
  const isNew = id === undefined;
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { can } = usePermissions();
  const api = partnersApi(kind);
  const perm = partnerPerm(kind);
  const base = `/masters/${kind}`;
  const other: PartnerKind = kind === 'customers' ? 'suppliers' : 'customers';

  const q = useQuery({ queryKey: [`partners-${kind}`, 'detail', id], queryFn: () => api.get(id as string), enabled: !isNew });
  const refreshAll = async () => { await qc.invalidateQueries({ queryKey: [`partners-${kind}`] }); };
  const toggle = useActionMutation({
    mutationFn: (p: { id: string; version: number; active: boolean }) => (p.active ? api.deactivate(p.id, p.version) : api.activate(p.id, p.version)),
    invalidate: [`partners-${kind}`], successMessage: tc('actions.saved'),
  });
  const enableOther = useActionMutation({ mutationFn: (pid: string) => api.enableOther(pid), invalidate: [`partners-${kind}`, `partners-${other}`], successMessage: t('partners.enabledOther', { other: t(`partners.${other}.single`) }) });

  if (!isNew && q.isLoading) return <FormSkeleton fields={8} />;
  if (!isNew && (q.isError || !q.data)) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;

  const p = q.data;
  const readOnly = isNew ? !can(`${perm}.create`) : !can(`${perm}.edit`);
  const title = isNew ? t(`partners.${kind}.new`) : (p?.name ?? '');

  const onDelete = async () => {
    if (!p) return;
    if (!(await confirm({ title: t('common.deleteTitle', { name: p.name }), message: t('partners.deleteMessage'), confirmLabel: tc('actions.delete'), danger: true }))) return;
    try {
      await api.remove(p.id);
      await refreshAll();
      void navigate(base, { replace: true });
    } catch (e) {
      if (isApiError(e) && e.code === 'HAS_DEPENDENCIES') {
        if (await confirm({ title: t('partners.hasDeps'), message: t('partners.hasDepsMessage'), confirmLabel: t('common.deactivate') })) toggle.mutate({ id: p.id, version: p.version, active: true });
      } else notifications.show({ color: 'red', message: errorMessage(tc, e) });
    }
  };

  return (
    <>
      <PageHeader
        title={title}
        description={p ? <>{p.code}{p.tax_id ? ` · ${p.tax_id}` : ''} · <DateText value={p.created_at} /></> : undefined}
        breadcrumbs={[{ label: t(`partners.${kind}.title`), to: base }, { label: title }]}
        badges={p ? <>
          <StatusBadge code={p.is_active ? 'active' : 'inactive'} />
          {p.is_customer && p.is_supplier && <Badge variant="default">{t('partners.both')}</Badge>}
        </> : undefined}
        actions={
          p && can(`${perm}.edit`) ? (
            <Menu position="bottom-end">
              <Menu.Target><ActionIcon size="lg" aria-label={tc('table.rowMenu')}><IconDots size={20} /></ActionIcon></Menu.Target>
              <Menu.Dropdown>
                {p.is_active ? (
                  <Menu.Item onClick={async () => { if (await confirm({ title: t('common.deactivateTitle', { name: p.name }), message: t('partners.deactivateMessage'), confirmLabel: t('common.deactivate'), danger: true })) toggle.mutate({ id: p.id, version: p.version, active: true }); }}>{t('common.deactivate')}</Menu.Item>
                ) : (
                  <Menu.Item onClick={() => toggle.mutate({ id: p.id, version: p.version, active: false })}>{t('common.activate')}</Menu.Item>
                )}
                {((kind === 'customers' && !p.is_supplier) || (kind === 'suppliers' && !p.is_customer)) && can(`${partnerPerm(other)}.create`) && (
                  <Menu.Item onClick={() => enableOther.mutate(p.id)}>{t(`partners.enable_${other}`)}</Menu.Item>
                )}
                <Menu.Item color="red" onClick={() => void onDelete()}>{tc('actions.delete')}</Menu.Item>
              </Menu.Dropdown>
            </Menu>
          ) : undefined
        }
      />
      {p && !p.is_active && (
        <Alert color="gray" mb="md" role="status" title={t('partners.inactiveTitle')}>
          {t(`partners.${kind}.inactiveText`)}{' '}
          {can(`${perm}.edit`) && <Button size="xs" variant="default" onClick={() => toggle.mutate({ id: p.id, version: p.version, active: false })}>{t('partners.reactivate')}</Button>}
        </Alert>
      )}
      {p?.warnings?.some((w) => w.code === 'DUPLICATE_TAX_ID') && <Alert color="yellow" mb="md" role="status">{t('partners.dupTaxId')}</Alert>}
      <MasterForm<V>
        key={`${id ?? 'new'}-${p?.version ?? 0}`}
        schema={partnerSchema}
        defaultValues={p ? toValues(p, kind) : emptyPartner()}
        readOnly={readOnly}
        fieldLabels={{ name: t('partners.legalName'), tax_id: t('partners.taxId'), email: t('partners.email'), addresses: t('partners.tabs.addresses'), contacts: t('partners.tabs.contacts'), credit_limit: t('partners.creditLimit') }}
        onReload={() => void q.refetch()}
        onSubmit={async (v) => {
          const payload = toPayload(v, kind);
          const saved = isNew ? await api.create(payload) : await api.update(id, { ...payload, version: p?.version ?? 0 });
          await refreshAll();
          const dup = saved.warnings?.find((w) => w.code === 'DUPLICATE_TAX_ID');
          notifications.show({ color: dup ? 'yellow' : 'green', message: dup ? t('partners.savedWithDup') : tc('actions.saved'), autoClose: dup ? 10000 : 4000 });
          if (isNew) void navigate(`${base}/${saved.id}`, { replace: true });
        }}
      >
        <PartnerTabs kind={kind} excludeId={id} />
      </MasterForm>
    </>
  );
}

export const CustomerDetailPage = () => <PartnerDetailPage kind="customers" />;
export const SupplierDetailPage = () => <PartnerDetailPage kind="suppliers" />;
