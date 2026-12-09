import { useState } from 'react';
import { Paper, Table, Title, SimpleGrid } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import { currenciesApi } from '@/api/endpoints';
import { MasterForm } from '@/shared/components/MasterForm';
import { PageHeader } from '@/shared/components/PageHeader';
import { DateFormField, DecimalField } from '@/shared/components/fields';
import { EmptyState, ErrorState, TableSkeleton } from '@/shared/components/states';
import { DateText } from '@/shared/components/ValueText';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { decimalString } from '@/shared/lib/forms';

const schema = z.object({ date: z.string().min(1, 'validation.required'), rate: decimalString({ required: true, min: '0', minExclusive: true }) });
type Values = z.infer<typeof schema>;

export function CurrencyRatesPage() {
  const { code = '' } = useParams();
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const qc = useQueryClient();
  const [formKey, setFormKey] = useState(0);
  const rates = useQuery({ queryKey: ['master-currencies', 'rates', code], queryFn: () => currenciesApi.rates(code) });

  return (
    <>
      <PageHeader title={t('currencies.ratesTitle', { code })} breadcrumbs={[{ label: t('currencies.title'), to: '/masters/currencies' }, { label: code }]} />
      <SimpleGrid cols={{ base: 1, md: 2 }} spacing="lg">
        <Paper p="md">
          {rates.isLoading ? <TableSkeleton rows={5} columns={2} /> : rates.isError ? <ErrorState error={rates.error} onRetry={() => void rates.refetch()} /> : !rates.data?.items.length ? (
            <EmptyState title={t('currencies.noRates')} />
          ) : (
            <Table aria-label={t('currencies.ratesTitle', { code })}>
              <Table.Thead><Table.Tr><Table.Th scope="col">{t('currencies.date')}</Table.Th><Table.Th scope="col" style={{ textAlign: 'right' }}>{t('currencies.rate')}</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {rates.data.items.map((r) => (
                  <Table.Tr key={r.id}><Table.Td><DateText value={r.date} /></Table.Td><Table.Td className="num">{r.rate}</Table.Td></Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          )}
        </Paper>
        {can('masterdata.currency.edit') && (
          <Paper p="md" component="section" aria-labelledby="rate-new">
            <Title order={2} id="rate-new" mb="sm">{t('currencies.newRate')}</Title>
            <MasterForm<Values>
              key={formKey}
              layout="inline"
              schema={schema}
              defaultValues={{ date: '', rate: '' }}
              onSubmit={async (v) => {
                await currenciesApi.addRate(code, v);
                await qc.invalidateQueries({ queryKey: ['master-currencies', 'rates', code] });
                notifications.show({ color: 'green', message: tc('actions.saved') });
                setFormKey((k) => k + 1);
              }}
            >
              <div style={{ display: 'grid', gap: 'var(--erp-sp-3)' }}>
                <DateFormField<Values> name="date" label={t('currencies.date')} required />
                <DecimalField<Values> name="rate" label={t('currencies.rateLabel', { code })} required decimals={6} description={t('currencies.rateHint')} />
              </div>
            </MasterForm>
          </Paper>
        )}
      </SimpleGrid>
    </>
  );
}
