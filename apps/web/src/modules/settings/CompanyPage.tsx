import { useRef, useState } from 'react';
import { Avatar, Button, FileButton, Group, Paper, Radio, SimpleGrid, Stack, Table, Tabs, Text, Title } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconLock } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Controller } from 'react-hook-form';
import { useSearchParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import { companyApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import type { CompanyOut, FiscalYearOut, SettingsOut } from '@/api/types';
import { useSession } from '@/app/session-context';
import { MasterForm } from '@/shared/components/MasterForm';
import { PageHeader } from '@/shared/components/PageHeader';
import { EmptyState, ErrorState, FormSkeleton } from '@/shared/components/states';
import { DateFormField, SelectField, TextField } from '@/shared/components/fields';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { DateText } from '@/shared/components/ValueText';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { blankToNull, optionalText, requiredText } from '@/shared/lib/forms';
import { useCurrencyOptions, usePaymentTermOptions, useWarehouseOptions } from '../masterdata/lookups';

const MAX_LOGO = 512 * 1024;
const LOGO_TYPES = ['image/png', 'image/jpeg', 'image/svg+xml'];

// ---------- Empresa ----------
const companySchema = z.object({
  legal_name: requiredText(200), trade_name: optionalText(200), tax_id: requiredText(40),
  street: requiredText(200), street2: optionalText(200), postal_code: requiredText(20), city: requiredText(100),
  province: optionalText(100), country_code: z.string().length(2, 'validation.required'),
  base_currency: z.string().min(1, 'validation.required'), fiscal_year_start_month: z.string().min(1, 'validation.required'),
});
type CompanyValues = z.infer<typeof companySchema>;

function LogoUploader({ company, canEdit }: { company: CompanyOut; canEdit: boolean }) {
  const { t } = useTranslation('settings');
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const resetRef = useRef<() => void>(null);
  const upload = async (file: File | null) => {
    if (!file) return;
    setError(null);
    if (!LOGO_TYPES.includes(file.type)) return setError(t('company.logoType'));
    if (file.size > MAX_LOGO) return setError(t('company.logoSize'));
    setBusy(true);
    try {
      await companyApi.uploadLogo(file);
      await qc.invalidateQueries();
      notifications.show({ color: 'green', message: t('company.logoSaved') });
    } catch (e) {
      setError(isApiError(e) && e.status === 413 ? t('company.logoSize') : isApiError(e) && e.code === 'UNSUPPORTED_FILE_TYPE' ? t('company.logoType') : t('company.logoFailed'));
    } finally {
      setBusy(false);
      resetRef.current?.();
    }
  };
  return (
    <Group align="center" gap="md">
      <Avatar src={company.logo_url} alt={company.logo_url ? t('company.logoAlt') : ''} size={64} radius="sm">{company.legal_name.slice(0, 2)}</Avatar>
      <Stack gap={4}>
        <Text size="sm" fw={500}>{t('company.logo')}</Text>
        {canEdit && (
          <FileButton resetRef={resetRef} onChange={(f) => void upload(f)} accept={LOGO_TYPES.join(',')}>
            {(props) => <Button {...props} variant="default" size="xs" loading={busy}>{t('company.logoChange')}</Button>}
          </FileButton>
        )}
        <Text size="xs" c="dimmed">{t('company.logoHint')}</Text>
        {error && <Text size="xs" c="var(--erp-danger-fg)" role="alert">{error}</Text>}
      </Stack>
    </Group>
  );
}

function CompanyTab() {
  const { t } = useTranslation('settings');
  const { t: tc } = useTranslation();
  const qc = useQueryClient();
  const { can } = usePermissions();
  const q = useQuery({ queryKey: ['company'], queryFn: companyApi.get });
  const currencies = useCurrencyOptions();
  if (q.isLoading) return <FormSkeleton />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const c = q.data;
  const canEdit = can('core.company.edit');
  const defaults: CompanyValues = {
    legal_name: c.legal_name, trade_name: c.trade_name ?? '', tax_id: c.tax_id, street: c.address.street ?? '', street2: c.address.street2 ?? '',
    postal_code: c.address.postal_code ?? '', city: c.address.city ?? '', province: c.address.province ?? '', country_code: c.address.country_code ?? 'ES',
    base_currency: c.base_currency, fiscal_year_start_month: String(c.fiscal_year_start_month),
  };
  const months = Array.from({ length: 12 }, (_, i) => ({ value: String(i + 1), label: new Intl.DateTimeFormat('es', { month: 'long' }).format(new Date(2000, i, 1)) }));
  const currencyData = currencies.some((x) => x.value === c.base_currency) ? currencies : [{ value: c.base_currency, label: c.base_currency }, ...currencies];

  return (
    <MasterForm<CompanyValues>
      key={c.version}
      schema={companySchema}
      defaultValues={defaults}
      readOnly={!canEdit}
      onReload={() => void q.refetch()}
      fieldLabels={{ legal_name: t('company.legalName'), tax_id: t('company.taxId'), street: t('company.street'), postal_code: t('company.postalCode'), city: t('company.city') }}
      onSubmit={async (v) => {
        await companyApi.update({
          version: c.version, legal_name: v.legal_name.trim(), trade_name: blankToNull(v.trade_name), tax_id: v.tax_id.trim(),
          address: { street: v.street.trim(), street2: blankToNull(v.street2), postal_code: v.postal_code.trim(), city: v.city.trim(), province: blankToNull(v.province), country_code: v.country_code.toUpperCase() },
          base_currency: v.base_currency, fiscal_year_start_month: Number(v.fiscal_year_start_month),
        });
        await qc.invalidateQueries();
        notifications.show({ color: 'green', message: tc('actions.saved') });
      }}
    >
      <Stack gap="md">
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          <TextField<CompanyValues> name="legal_name" label={t('company.legalName')} required />
          <TextField<CompanyValues> name="trade_name" label={t('company.tradeName')} />
          <TextField<CompanyValues> name="tax_id" label={t('company.taxId')} required />
        </SimpleGrid>
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          <TextField<CompanyValues> name="street" label={t('company.street')} required />
          <TextField<CompanyValues> name="street2" label={t('company.street2')} />
          <TextField<CompanyValues> name="postal_code" label={t('company.postalCode')} required />
          <TextField<CompanyValues> name="city" label={t('company.city')} required />
          <TextField<CompanyValues> name="province" label={t('company.province')} />
          <TextField<CompanyValues> name="country_code" label={t('company.country')} required maxLength={2} description={t('company.countryHint')} />
        </SimpleGrid>
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          <SelectField<CompanyValues> name="base_currency" label={t('company.baseCurrency')} required data={currencyData} searchable description={<><IconLock size={12} aria-hidden /> {t('company.currencyLocked')}</>} />
          <SelectField<CompanyValues> name="fiscal_year_start_month" label={t('company.fiscalStart')} required data={months} />
        </SimpleGrid>
        <LogoUploader company={c} canEdit={canEdit} />
      </Stack>
    </MasterForm>
  );
}

// ---------- Ajustes ----------
const settingsSchema = z.object({
  locale: z.string().min(1, 'validation.required'), timezone: z.string().min(1, 'validation.required'), date_format: z.string().min(1, 'validation.required'),
  session_idle_minutes: z.string().regex(/^\d+$/, 'validation.integer').refine((v) => Number(v) >= 5 && Number(v) <= 480, 'validation.range'),
  default_prices_include_tax: z.enum(['true', 'false']), tax_id_uniqueness: z.enum(['warn', 'block']),
  default_warehouse_id: z.string(), default_payment_term_id: z.string(),
});
type SettingsValues = z.infer<typeof settingsSchema>;

const DATE_FORMATS = ['dd/mm/yyyy', 'mm/dd/yyyy', 'yyyy-mm-dd'];
const LOCALES = ['es-ES', 'es-MX', 'es-AR', 'en-US', 'en-GB'];

function SettingsTab() {
  const { t } = useTranslation('settings');
  const { t: tc } = useTranslation();
  const qc = useQueryClient();
  const { can } = usePermissions();
  const q = useQuery({ queryKey: ['company', 'settings'], queryFn: companyApi.settings });
  const warehouses = useWarehouseOptions();
  const terms = usePaymentTermOptions();
  if (q.isLoading) return <FormSkeleton />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const s: SettingsOut = q.data;
  const zones = typeof Intl.supportedValuesOf === 'function' ? Intl.supportedValuesOf('timeZone') : ['Europe/Madrid'];
  const withCurrent = (list: string[], cur: string) => (list.includes(cur) ? list : [cur, ...list]);
  const defaults: SettingsValues = {
    locale: s.locale, timezone: s.timezone, date_format: s.date_format, session_idle_minutes: String(s.session_idle_minutes),
    default_prices_include_tax: s.default_prices_include_tax ? 'true' : 'false', tax_id_uniqueness: s.tax_id_uniqueness,
    default_warehouse_id: s.default_warehouse_id ?? '', default_payment_term_id: s.default_payment_term_id ?? '',
  };
  return (
    <MasterForm<SettingsValues>
      key={s.version}
      schema={settingsSchema}
      defaultValues={defaults}
      readOnly={!can('core.company.edit')}
      onReload={() => void q.refetch()}
      onSubmit={async (v) => {
        await companyApi.updateSettings({
          version: s.version, locale: v.locale, timezone: v.timezone, date_format: v.date_format, session_idle_minutes: Number(v.session_idle_minutes),
          default_prices_include_tax: v.default_prices_include_tax === 'true', tax_id_uniqueness: v.tax_id_uniqueness,
          default_warehouse_id: v.default_warehouse_id || null, default_payment_term_id: v.default_payment_term_id || null,
        });
        await qc.invalidateQueries();
        notifications.show({ color: 'green', message: tc('actions.saved') });
      }}
    >
      <Stack gap="md">
        <SimpleGrid cols={{ base: 1, md: 3 }}>
          <SelectField<SettingsValues> name="locale" label={t('settings.locale')} required data={withCurrent(LOCALES, s.locale)} />
          <SelectField<SettingsValues> name="timezone" label={t('settings.timezone')} required searchable data={withCurrent(zones, s.timezone)} />
          <SelectField<SettingsValues> name="date_format" label={t('settings.dateFormat')} required data={withCurrent(DATE_FORMATS, s.date_format)} />
        </SimpleGrid>
        <TextField<SettingsValues> name="session_idle_minutes" label={t('settings.idleMinutes')} required inputMode="numeric" w={220} description={t('settings.idleHint')} />
        <Controller<SettingsValues, 'default_prices_include_tax'> name="default_prices_include_tax" render={({ field }) => (
          <Radio.Group label={t('settings.pricesIncludeTax')} value={field.value} onChange={field.onChange}>
            <Group mt="xs"><Radio value="true" label={tc('common.yes')} /><Radio value="false" label={tc('common.no')} /></Group>
          </Radio.Group>
        )} />
        <Controller<SettingsValues, 'tax_id_uniqueness'> name="tax_id_uniqueness" render={({ field }) => (
          <Radio.Group label={t('settings.taxIdUniqueness')} description={t('settings.taxIdHint')} value={field.value} onChange={field.onChange}>
            <Group mt="xs"><Radio value="warn" label={t('settings.warn')} /><Radio value="block" label={t('settings.block')} /></Group>
          </Radio.Group>
        )} />
        <SimpleGrid cols={{ base: 1, md: 2 }}>
          <SelectField<SettingsValues> name="default_warehouse_id" label={t('settings.defaultWarehouse')} clearable data={warehouses} />
          <SelectField<SettingsValues> name="default_payment_term_id" label={t('settings.defaultTerm')} clearable data={terms} />
        </SimpleGrid>
      </Stack>
    </MasterForm>
  );
}

// ---------- Series (lectura) ----------
function SeriesTab() {
  const { t } = useTranslation('settings');
  const q = useQuery({ queryKey: ['company', 'series'], queryFn: companyApi.series });
  if (q.isLoading) return <FormSkeleton fields={4} />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!q.data?.length) return <EmptyState title={t('series.empty')} />;
  return (
    <Table.ScrollContainer minWidth={600}>
      <Table aria-label={t('tabs.series')}>
        <Table.Thead><Table.Tr>
          <Table.Th scope="col">{t('series.type')}</Table.Th><Table.Th scope="col">{t('series.code')}</Table.Th><Table.Th scope="col">{t('series.prefix')}</Table.Th>
          <Table.Th scope="col">{t('series.padding')}</Table.Th><Table.Th scope="col">{t('series.next')}</Table.Th><Table.Th scope="col">{t('series.status')}</Table.Th>
        </Table.Tr></Table.Thead>
        <Table.Tbody>
          {q.data.map((s) => (
            <Table.Tr key={s.id}>
              <Table.Td>{t(`series.types.${s.document_type}`, { defaultValue: s.document_type })}</Table.Td><Table.Td>{s.code}</Table.Td><Table.Td>{s.prefix}</Table.Td><Table.Td>{s.padding}</Table.Td>
              <Table.Td>{s.next_numbers.map((n) => `${n.fiscal_year_code}: ${n.next_number}`).join(' · ')}</Table.Td>
              <Table.Td><StatusBadge code={s.is_active ? 'active' : 'inactive'} />{s.is_default ? ` ${t('series.default')}` : ''}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

// ---------- Ejercicios ----------
const fySchema = z.object({ code: requiredText(20), start_date: z.string().min(1, 'validation.required'), end_date: z.string().min(1, 'validation.required') })
  .refine((v) => !v.start_date || !v.end_date || v.end_date >= v.start_date, { path: ['end_date'], message: 'validation.dateOrder' });
type FyValues = z.infer<typeof fySchema>;

function FiscalYearsTab() {
  const { t } = useTranslation('settings');
  const { t: tc } = useTranslation();
  const qc = useQueryClient();
  const { can } = usePermissions();
  const q = useQuery({ queryKey: ['company', 'fiscal-years'], queryFn: companyApi.fiscalYears });
  const [formKey, setFormKey] = useState(0);
  if (q.isLoading) return <FormSkeleton fields={4} />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const rows: FiscalYearOut[] = q.data ?? [];
  return (
    <Stack gap="lg">
      {rows.length === 0 ? <EmptyState title={t('fiscal.empty')} description={t('fiscal.emptyHint')} /> : (
        <Table aria-label={t('tabs.fiscal')}>
          <Table.Thead><Table.Tr><Table.Th scope="col">{t('fiscal.code')}</Table.Th><Table.Th scope="col">{t('fiscal.start')}</Table.Th><Table.Th scope="col">{t('fiscal.end')}</Table.Th><Table.Th scope="col">{t('fiscal.status')}</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {rows.map((r) => (
              <Table.Tr key={r.id}>
                <Table.Td>{r.code}</Table.Td><Table.Td><DateText value={r.start_date} /></Table.Td><Table.Td><DateText value={r.end_date} /></Table.Td>
                <Table.Td><StatusBadge code={r.status === 'open' ? 'active' : 'closed'} label={t(`fiscal.${r.status}`)} /></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {can('core.company.edit') && (
        <Paper p="md" component="section" aria-labelledby="fy-new">
          <Title order={3} id="fy-new" mb="sm">{t('fiscal.new')}</Title>
          <MasterForm<FyValues>
            key={formKey}
            layout="inline"
            schema={fySchema}
            defaultValues={{ code: '', start_date: '', end_date: '' }}
            submitLabel={t('fiscal.create')}
            onSubmit={async (v) => {
              await companyApi.createFiscalYear(v);
              await qc.invalidateQueries({ queryKey: ['company', 'fiscal-years'] });
              notifications.show({ color: 'green', message: tc('actions.saved') });
              setFormKey((k) => k + 1);
            }}
          >
            {(form) => (
              <SimpleGrid cols={{ base: 1, md: 3 }}>
                <TextField<FyValues> name="code" label={t('fiscal.code')} required />
                <DateFormField<FyValues> name="start_date" label={t('fiscal.start')} required />
                <DateFormField<FyValues> name="end_date" label={t('fiscal.end')} required min={form.watch('start_date') || undefined} />
              </SimpleGrid>
            )}
          </MasterForm>
        </Paper>
      )}
    </Stack>
  );
}

export function CompanyPage() {
  const { t } = useTranslation('settings');
  const { t: tc } = useTranslation();
  const { me } = useSession();
  const { can } = usePermissions();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get('tab') ?? 'company';
  return (
    <>
      <PageHeader title={t('company.title')} description={me.active_company.name} breadcrumbs={[{ label: tc('nav.groups.settings') }, { label: t('company.title') }]} />
      <Tabs value={tab} onChange={(v) => setSp({ tab: v ?? 'company' }, { replace: true })} keepMounted={false}>
        <Tabs.List aria-label={t('company.title')}>
          <Tabs.Tab value="company">{t('tabs.company')}</Tabs.Tab>
          <Tabs.Tab value="settings">{t('tabs.settings')}</Tabs.Tab>
          {can('core.company.view') && <Tabs.Tab value="series">{t('tabs.series')}</Tabs.Tab>}
          {can('core.company.view') && <Tabs.Tab value="fiscal">{t('tabs.fiscal')}</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="company" pt="md"><CompanyTab /></Tabs.Panel>
        <Tabs.Panel value="settings" pt="md"><SettingsTab /></Tabs.Panel>
        <Tabs.Panel value="series" pt="md"><SeriesTab /></Tabs.Panel>
        <Tabs.Panel value="fiscal" pt="md"><FiscalYearsTab /></Tabs.Panel>
      </Tabs>
    </>
  );
}
