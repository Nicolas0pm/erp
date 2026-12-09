import { useState } from 'react';
import { Alert, Button, Checkbox, Group, Select, SimpleGrid, Stack, Table, Text, TextInput, Textarea } from '@mantine/core';
import { useHotkeys } from '@mantine/hooks';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { isApiError } from '@/api/http';
import { paymentsApi } from '@/api/docs';
import { useSession } from '@/app/session-context';
import { DateField } from '@/shared/components/DateFields';
import { DecimalInput, MoneyInput } from '@/shared/components/DecimalInputs';
import { ErrorState, TableSkeleton } from '@/shared/components/states';
import { Money, DateText } from '@/shared/components/ValueText';
import { PageHeader } from '@/shared/components/PageHeader';
import { splitServerErrors } from '@/shared/documents/serverErrors';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { todayIn } from '@/shared/lib/dates';
import { errorMessage } from '@/shared/lib/errors';
import { compareDecimal } from '@/shared/lib/money';
import { usePaymentMethodOptions } from '@/modules/masterdata/lookups';
import { PartnerSelect } from '@/modules/purchases/PartnerSelect';
import { autoAllocate, sumAllocation } from './allocation';

/**
 * Registro de pago (o cobro) con asignación a partidas abiertas (docs/07 §7.17, F1 mínimo: Σ asignaciones = importe).
 * Editar el importe reparte de la partida más antigua a la más reciente (Alt+A); editar una asignación recalcula el importe.
 */
export function PaymentFormPage() {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const f = useCompanyFormat();
  const { me } = useSession();
  const methods = usePaymentMethodOptions();
  const [sp] = useSearchParams();
  const direction = sp.get('direction') === 'inbound' ? 'inbound' : 'outbound';
  const docParam = sp.get('document_id');

  const [partnerId, setPartnerId] = useState(sp.get('partner_id') ?? '');
  const [partnerLabel, setPartnerLabel] = useState('');
  const [date, setDate] = useState(todayIn(me.active_company.timezone));
  const [methodId, setMethodId] = useState('');
  const [reference, setReference] = useState('');
  const [notes, setNotes] = useState('');
  const [alloc, setAlloc] = useState<Record<string, string> | null>(null);
  const [amountText, setAmountText] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const items = useQuery({ queryKey: ['open-items', direction, partnerId], queryFn: () => paymentsApi.openItems(direction, partnerId), enabled: !!partnerId });
  const rows = items.data ?? [];
  // Sin ediciones del usuario, la partida indicada en la URL llega preasignada por su pendiente.
  const effective: Record<string, string> = alloc ?? Object.fromEntries(rows.filter((r) => r.document.id === docParam).map((r) => [r.document.id, r.residual]));
  const sum = sumAllocation(effective);
  const amount = amountText ?? (compareDecimal(sum, '0') > 0 ? sum : '');
  const over = rows.some((r) => compareDecimal(effective[r.document.id] ?? '0', r.residual) > 0);
  const valid = !!partnerId && !!methodId && !!date && compareDecimal(sum, '0') > 0 && !over;
  const code = (c: string, params?: Record<string, unknown>) => tc(`errors.codes.${c}`, { defaultValue: tc('errors.invalidField'), ...(params ?? {}) });

  const setAmount = (v: string) => {
    setAmountText(v);
    setAlloc(autoAllocate(rows, v));
  };
  const setAllocation = (id: string, v: string) => {
    const next = { ...effective, [id]: v };
    if (v === '' || compareDecimal(v, '0') === 0) delete next[id];
    setAlloc(next);
    setAmountText(null);
  };
  useHotkeys([['alt+A', () => setAmount(amount)]], [], true);

  const submit = async () => {
    setSaving(true);
    setErrors({});
    setFormError(null);
    try {
      const p = await paymentsApi.create({
        direction, partner_id: partnerId, date, amount: sum, payment_method_id: methodId, reference: reference.trim() || null, notes: notes.trim() || null,
        allocations: Object.entries(effective).filter(([, v]) => compareDecimal(v || '0', '0') > 0).map(([document_id, v]) => ({ document_type: direction === 'outbound' ? 'supplier_invoice' as const : 'sales_invoice' as const, document_id, amount: v })),
      });
      await Promise.all([qc.invalidateQueries({ queryKey: ['payments'] }), qc.invalidateQueries({ queryKey: ['supplier-invoices'] }), qc.invalidateQueries({ queryKey: ['supplier-invoice'] }), qc.invalidateQueries({ queryKey: ['open-items'] })]);
      void navigate(`/treasury/payments/${p.id}`, { replace: true });
    } catch (e) {
      const s = splitServerErrors(e, code);
      setErrors(s.fields);
      const own = s.fields.direction ?? s.fields.allocations;
      if (own) setFormError(own);
      else if (Object.keys(s.fields).length === 0) setFormError(isApiError(e) ? errorMessage(tc, e) : tc('errors.generic'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <PageHeader
        title={t(`payments.formTitle.${direction}`)}
        breadcrumbs={[{ label: tc('nav.groups.purchases') }, { label: t('payments.title'), to: '/treasury/payments' }, { label: t('payments.new') }]}
      />
      <Stack gap="md" maw={980}>
        {formError && <Alert color="red" role="alert">{formError}</Alert>}
        <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
          <PartnerSelect
            kind={direction === 'outbound' ? 'suppliers' : 'customers'}
            label={direction === 'outbound' ? t('orders.supplier') : t('payments.customer')}
            withAsterisk
            value={partnerId || null}
            selectedLabel={partnerLabel}
            error={errors.partner_id}
            onChange={(v, o) => { setPartnerId(v ?? ''); setPartnerLabel(o?.label ?? ''); setAlloc(null); setAmountText(null); }}
          />
          <DateField label={t('fields.date')} required value={date || null} onChange={(v) => setDate(v ?? '')} format={f.dateFormat} clearable={false} error={errors.date} />
          <Select label={t('payments.method')} withAsterisk data={methods} value={methodId || null} onChange={(v) => setMethodId(v ?? '')} allowDeselect={false} error={errors.payment_method_id} />
          <TextInput label={t('payments.reference')} value={reference} onChange={(e) => setReference(e.currentTarget.value)} error={errors.reference} />
          <MoneyInput label={t('payments.amount')} withAsterisk currency={f.currency} value={amount} onValueChange={setAmount} min="0" minExclusive error={errors.amount} aria-keyshortcuts="Alt+A" description={t('payments.amountHint')} />
        </SimpleGrid>
        <Textarea label={t('fields.notes')} value={notes} onChange={(e) => setNotes(e.currentTarget.value)} autosize minRows={1} maxRows={3} />

        <Text fw={600}>{t('payments.openItems')}</Text>
        {!partnerId && <Text size="sm" c="dimmed">{t('payments.pickPartner')}</Text>}
        {partnerId && items.isLoading && <TableSkeleton columns={6} rows={3} />}
        {items.isError && <ErrorState error={items.error} onRetry={() => void items.refetch()} />}
        {items.isSuccess && rows.length === 0 && <Alert color="gray" role="status">{t('payments.noOpenItems')}</Alert>}
        {rows.length > 0 && (
          <Table aria-label={t('payments.openItems')} verticalSpacing={4}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th w={36}><span className="visually-hidden">{t('generate.selectAll')}</span></Table.Th>
                <Table.Th>{t('payments.document')}</Table.Th><Table.Th>{t('invoices.due')}</Table.Th>
                <Table.Th ta="right">{t('payments.total')}</Table.Th><Table.Th ta="right">{t('invoices.residual')}</Table.Th>
                <Table.Th ta="right" w={170}>{t('payments.allocate')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {[...rows].sort((a, b) => a.due_date.localeCompare(b.due_date)).map((r) => {
                const v = effective[r.document.id] ?? '';
                const isOver = v !== '' && compareDecimal(v, r.residual) > 0;
                return (
                  <Table.Tr key={r.document.id}>
                    <Table.Td><Checkbox aria-label={t('payments.selectDoc', { number: r.document.number })} checked={v !== ''} onChange={(e) => setAllocation(r.document.id, e.currentTarget.checked ? r.residual : '')} /></Table.Td>
                    <Table.Td><Text component={Link} to={`/purchases/invoices/${r.document.id}`} size="sm">{r.document.number}</Text></Table.Td>
                    <Table.Td><DateText value={r.due_date} /></Table.Td>
                    <Table.Td ta="right"><Money value={r.total} /></Table.Td>
                    <Table.Td ta="right"><Money value={r.residual} /></Table.Td>
                    <Table.Td>
                      <DecimalInput size="xs" aria-label={t('payments.allocateTo', { number: r.document.number })} value={v} onValueChange={(x) => setAllocation(r.document.id, x)} min="0" error={isOver ? t('payments.exceedsResidual') : errors[`allocations.${rows.indexOf(r)}.amount`]} />
                    </Table.Td>
                  </Table.Tr>
                );
              })}
            </Table.Tbody>
          </Table>
        )}
        <Group justify="space-between">
          <Text size="sm">{t('payments.allocated')}: <b><Money value={sum} /></b></Text>
          <Group>
            <Button variant="default" component={Link} to="/treasury/payments">{tc('actions.cancel')}</Button>
            <Button onClick={() => void submit()} loading={saving} disabled={!valid}>{t('payments.register')}</Button>
          </Group>
        </Group>
      </Stack>
    </>
  );
}
