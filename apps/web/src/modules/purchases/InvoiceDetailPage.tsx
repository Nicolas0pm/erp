import { useMemo, useState } from 'react';
import { ActionIcon, Alert, Anchor, Button, Group, Stack, Table, Text, TextInput } from '@mantine/core';
import { IconCash, IconDeviceFloppy, IconPlus, IconTrash } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { companyApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { relatedApi, supplierInvoicesApi } from '@/api/manual/client';
import type { SupplierInvoiceIn, SupplierInvoiceOut } from '@/api/manual/types';
import { useSession } from '@/app/session-context';
import { ConflictDialog } from '@/shared/components/ConflictDialog';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { DateField } from '@/shared/components/DateFields';
import { DecimalInput } from '@/shared/components/DecimalInputs';
import { ErrorState, FormSkeleton } from '@/shared/components/states';
import { DateText, Money } from '@/shared/components/ValueText';
import { computeTotals } from '@/shared/documents/calc';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { DocumentHeader, type DocAction } from '@/shared/documents/DocumentHeader';
import { DocumentLayout } from '@/shared/documents/DocumentLayout';
import { LinesEditor } from '@/shared/documents/LinesEditor';
import type { EditorLine } from '@/shared/documents/lineTypes';
import { ReasonDialog } from '@/shared/documents/ReasonDialog';
import { RelatedDocuments } from '@/shared/documents/RelatedDocuments';
import { splitServerErrors } from '@/shared/documents/serverErrors';
import { TotalsPanel } from '@/shared/documents/TotalsPanel';
import { useDocumentActions } from '@/shared/documents/useDocumentActions';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { todayIn } from '@/shared/lib/dates';
import { compareDecimal, sumDecimals } from '@/shared/lib/money';
import { CommonFields, type CommonHeader } from './CommonFields';
import { editorToLineIn, lineOutToEditor, usePurchaseLookups, usePurchaseProductService } from './docLines';
import { usePricesModeChange } from './usePricesMode';

interface InvoiceHeader extends CommonHeader {
  supplier_invoice_number: string;
}
interface Due {
  key: string;
  due_date: string;
  amount: string;
}

export function InvoiceDetailPage() {
  const { id } = useParams();
  const { t: tc } = useTranslation();
  const q = useQuery({ queryKey: ['supplier-invoice', id], queryFn: () => supplierInvoicesApi.get(id as string), enabled: !!id });
  if (!id) return <InvoiceEditor key="new" doc={null} />;
  if (q.isLoading) return <FormSkeleton fields={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error ?? new Error(tc('errors.generic'))} onRetry={() => void q.refetch()} />;
  return <InvoiceEditor key={`${q.data.id}:${q.data.version}`} doc={q.data} onReload={() => void q.refetch()} />;
}

function InvoiceEditor({ doc, onReload }: { doc: SupplierInvoiceOut | null; onReload?: () => void }) {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { me } = useSession();
  const { can } = usePermissions();
  const f = useCompanyFormat();
  const { taxRefs, allTaxRefs, uomOpts } = usePurchaseLookups();
  const service = usePurchaseProductService(allTaxRefs, uomOpts);
  const settings = useQuery({ queryKey: ['company', 'settings'], queryFn: companyApi.settings, enabled: can('core.company.view'), staleTime: 5 * 60_000 });
  const today = todayIn(me.active_company.timezone);
  const isNew = doc === null;
  const editable = isNew ? can('purchasing.invoice.create') : doc.status === 'draft' && can('purchasing.invoice.edit');

  const [header, setHeader] = useState<InvoiceHeader>(() => ({
    partner_id: doc?.partner.partner_id ?? '',
    partner_label: doc ? `${doc.partner.code} · ${doc.partner.name}` : '',
    date: doc?.date ?? today,
    payment_term_id: doc?.payment_term_id ?? '',
    prices_include_tax: doc?.prices_include_tax ?? false,
    notes: doc?.notes ?? '',
    supplier_invoice_number: doc?.supplier_invoice_number ?? '',
  }));
  const [lines, setLines] = useState<EditorLine[]>(() => (doc ? doc.lines.map((l) => lineOutToEditor(l, uomOpts)) : []));
  const [dues, setDues] = useState<Due[]>([]);
  const snapshot = () => JSON.stringify({ header, lines: lines.map((l) => ({ ...l, key: '' })), dues: dues.map((d) => ({ ...d, key: '' })) });
  const [initial] = useState(snapshot);
  const dirty = snapshot() !== initial;

  const [defaultsApplied, setDefaultsApplied] = useState(false);
  if (isNew && !defaultsApplied && (settings.data || !can('core.company.view'))) {
    setDefaultsApplied(true);
    if (settings.data) setHeader((h) => ({ ...h, prices_include_tax: settings.data.default_prices_include_tax, payment_term_id: h.payment_term_id || settings.data.default_payment_term_id || '' }));
  }

  const [errors, setErrors] = useState<Record<string, string>>({});
  const [conflict, setConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [dup, setDup] = useState<{ id: string; number: string | null } | null>(null);
  const { busy, error, run } = useDocumentActions([['supplier-invoices'], ['supplier-invoice', doc?.id], ['purchase-orders'], ['related']]);
  const totals = useMemo(() => computeTotals(lines, { pricesIncludeTax: header.prices_include_tax }), [lines, header.prices_include_tax]);
  const onPricesModeChange = usePricesModeChange(lines, header.prices_include_tax);
  const code = (c: string, params?: Record<string, unknown>) => tc(`errors.codes.${c}`, { defaultValue: tc('errors.invalidField'), ...(params ?? {}) });

  /** Aviso temprano de número de proveedor duplicado (el servidor lo garantiza con un índice único). */
  const checkDuplicate = async () => {
    const num = header.supplier_invoice_number.trim();
    if (!num || !header.partner_id) return setDup(null);
    try {
      const r = await supplierInvoicesApi.list({ page: 1, page_size: 10, q: num, filters: { supplier_id: header.partner_id } });
      const hit = r.items.find((i) => i.supplier_invoice_number === num && i.id !== doc?.id && i.status !== 'cancelled');
      setDup(hit ? { id: hit.id, number: hit.number } : null);
    } catch {
      setDup(null);
    }
  };

  const save = async (): Promise<SupplierInvoiceOut | null> => {
    setSaving(true);
    setErrors({});
    const body: SupplierInvoiceIn = {
      partner_id: header.partner_id, date: header.date, prices_include_tax: header.prices_include_tax,
      payment_term_id: header.payment_term_id || null, notes: header.notes.trim() || null,
      supplier_invoice_number: header.supplier_invoice_number.trim(),
      due_dates_override: dues.length > 0 ? dues.map((d) => ({ due_date: d.due_date, amount: d.amount })) : null,
      lines: editorToLineIn(lines),
    };
    try {
      const saved = doc ? await supplierInvoicesApi.update(doc.id, { ...body, version: doc.version }) : await supplierInvoicesApi.create(body);
      qc.setQueryData(['supplier-invoice', saved.id], saved);
      await qc.invalidateQueries({ queryKey: ['supplier-invoices'] });
      if (!doc) void navigate(`/purchases/invoices/${saved.id}`, { replace: true });
      return saved;
    } catch (e) {
      if (isApiError(e) && e.code === 'VERSION_CONFLICT') setConflict(true);
      else {
        const s = splitServerErrors(e, code);
        setErrors(Object.keys(s.fields).length ? s.fields : { _general: s.general ? code(s.general.code) : tc('errors.generic') });
        if (isApiError(e) && e.code === 'DUPLICATE_SUPPLIER_INVOICE') setErrors({ supplier_invoice_number: code('DUPLICATE_SUPPLIER_INVOICE') });
      }
      return null;
    } finally {
      setSaving(false);
    }
  };

  const confirmInvoice = async () => {
    if (!doc) return;
    if (!(await confirm({ title: t('invoices.confirmTitle'), message: t('invoices.confirmMessage'), consequences: [t('invoices.confirmConsequence1'), t('invoices.confirmConsequence2')], confirmLabel: t('invoices.actions.confirm') }))) return;
    let d = doc;
    if (dirty) {
      const saved = await save();
      if (!saved) return;
      d = saved;
    }
    await run('confirm', () => supplierInvoicesApi.confirm(d.id, d.version), t('invoices.confirmed'));
  };
  const removeDraft = async () => {
    if (!doc) return;
    if (!(await confirm({ title: t('invoices.deleteTitle'), message: t('invoices.deleteMessage'), confirmLabel: t('invoices.actions.delete'), danger: true }))) return;
    const ok = await run('delete', () => supplierInvoicesApi.remove(doc.id).then(() => true), t('invoices.deleted'));
    if (ok) void navigate('/purchases/invoices');
  };

  const noLines = lines.length === 0;
  const missing = !header.partner_id || header.supplier_invoice_number.trim() === '';
  const hasPayments = !!doc && doc.amount_paid !== undefined && compareDecimal(doc.amount_paid, '0') > 0;
  const residual = doc?.amount_residual;
  const canPay = !!doc && doc.status === 'confirmed' && (residual === undefined || compareDecimal(residual, '0') > 0) && can(['treasury.payment.create', 'treasury.payment.create_outbound']);
  const payAct: DocAction = {
    key: 'pay', label: t('invoices.actions.pay'), icon: <IconCash size={16} aria-hidden />, hidden: !canPay,
    onClick: () => void navigate(`/treasury/payments/new?direction=outbound&partner_id=${doc?.partner.partner_id}&document_id=${doc?.id}`),
  };
  const confirmAct: DocAction = {
    key: 'confirm', label: t('invoices.actions.confirm'), loading: busy === 'confirm', hidden: !doc || doc.status !== 'draft' || !can('purchasing.invoice.approve'),
    disabled: noLines || missing || !!dup, disabledReason: dup ? t('invoices.duplicateBlocks') : noLines ? t('doc.noLines') : t('invoices.missing'), onClick: () => void confirmInvoice(),
  };
  const shownTotals = editable ? totals : (doc?.totals ?? totals);
  const installments = doc?.installments ?? [];

  return (
    <>
      <DocumentHeader
        back={{ label: t('invoices.title'), to: '/purchases/invoices' }}
        typeLabel={t('invoices.type')}
        number={doc?.number ?? doc?.internal_number}
        numberless={t('doc.draftSuffix')}
        cancelled={doc?.status === 'cancelled'}
        badges={doc && (
          <Group gap={6}>
            <DocStatusBadge status={doc.status} />
            {doc.status === 'confirmed' && doc.payment_status && <><Text size="xs" c="dimmed">{t('invoices.paymentStatus')}:</Text><DocStatusBadge status={doc.payment_status} /></>}
          </Group>
        )}
        summary={[
          doc ? <Anchor key="p" component={Link} to={`/masters/suppliers/${doc.partner.partner_id}`}>{doc.partner.name}</Anchor> : (header.partner_label || t('orders.noSupplier')),
          <DateText key="d" value={header.date} />,
          header.supplier_invoice_number ? <span key="n">{t('invoices.supplierNumberShort')} {header.supplier_invoice_number}</span> : '',
          <span key="t">{t('list.total')} <Money value={shownTotals.total} /></span>,
        ].filter((x) => x !== '')}
        primary={doc?.status === 'confirmed' ? payAct : confirmAct}
        buttons={[{ key: 'save', label: tc('actions.save'), icon: <IconDeviceFloppy size={16} aria-hidden />, loading: saving, hidden: !editable, disabled: !dirty && !isNew, onClick: () => void save() }]}
        menu={[
          { key: 'delete', label: t('invoices.actions.delete'), danger: true, hidden: !doc || doc.status !== 'draft' || !can('purchasing.invoice.edit'), onClick: () => void removeDraft() },
          { key: 'cancel', label: t('invoices.actions.cancel'), danger: true, hidden: !doc || doc.status !== 'confirmed' || !can('purchasing.invoice.cancel'), disabled: hasPayments, disabledReason: t('invoices.cancelBlocked'), onClick: () => setCancelOpen(true) },
        ]}
        notice={doc?.status === 'confirmed' ? t('invoices.notice.confirmed') : undefined}
        error={error ?? (errors._general ? <Text size="sm">{errors._general}</Text> : undefined)}
        busy={busy !== null || saving}
      />
      <DocumentLayout aside={doc ? <RelatedDocuments docType="supplier_invoice" docId={doc.id} fallback={doc.related} load={relatedApi.get} /> : undefined}>
        <CommonFields
          header={header}
          onChange={(p) => { setHeader((h) => ({ ...h, ...p })); if ('supplier_invoice_number' in p || 'partner_id' in p) setDup(null); }}
          onPricesModeChange={onPricesModeChange}
          readOnly={!editable}
          errors={errors}
          partnerLabel={t('orders.supplier')}
          extra={
            <TextInput
              label={t('invoices.supplierNumber')}
              withAsterisk
              value={header.supplier_invoice_number}
              readOnly={!editable}
              onChange={(e) => setHeader((h) => ({ ...h, supplier_invoice_number: e.currentTarget.value }))}
              onBlur={() => void checkDuplicate()}
              error={errors.supplier_invoice_number}
            />
          }
        />
        {dup && (
          <Alert color="orange" role="alert" title={t('invoices.duplicateTitle')}>
            {t('invoices.duplicateMessage', { number: header.supplier_invoice_number })}{' '}
            <Anchor component={Link} to={`/purchases/invoices/${dup.id}`}>{dup.number ?? t('list.noNumber')}</Anchor>
          </Alert>
        )}
        <LinesEditor
          caption={t('lines.caption')}
          lines={lines}
          onChange={setLines}
          productService={service}
          taxOptions={taxRefs}
          uomOptions={uomOpts}
          pricesIncludeTax={header.prices_include_tax}
          currency={f.currency}
          readOnly={!editable}
          priceLabel={t('orders.unitCost')}
          errors={errors}
        />
        <TotalsPanel totals={shownTotals} currency={f.currency} pricesIncludeTax={header.prices_include_tax} preview={editable} />
        {editable ? (
          <DueDatesEditor dues={dues} onChange={setDues} total={totals.total} errors={errors} />
        ) : installments.length > 0 && (
          <Stack gap="xs">
            <Text fw={600}>{t('invoices.installments')}</Text>
            <Table aria-label={t('invoices.installments')} maw={560}>
              <Table.Thead><Table.Tr><Table.Th>{t('invoices.due')}</Table.Th><Table.Th ta="right">{t('invoices.amount')}</Table.Th><Table.Th ta="right">{t('invoices.paid')}</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {installments.map((i, n) => (
                  <Table.Tr key={n}><Table.Td><DateText value={i.due_date} /></Table.Td><Table.Td ta="right"><Money value={i.amount} /></Table.Td><Table.Td ta="right"><Money value={i.amount_paid} /></Table.Td></Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </Stack>
        )}
      </DocumentLayout>
      <ConflictDialog opened={conflict} onCancel={() => setConflict(false)} onReload={() => { setConflict(false); onReload?.(); }} />
      <ReasonDialog
        opened={cancelOpen} title={t('invoices.cancelTitle')} message={t('invoices.cancelMessage')} confirmLabel={t('invoices.actions.cancel')} danger loading={busy === 'cancel'}
        onClose={() => setCancelOpen(false)}
        onConfirm={(reason) => void (async () => { if (doc) { await run('cancel', () => supplierInvoicesApi.cancel(doc.id, doc.version, reason), t('invoices.cancelled')); setCancelOpen(false); } })()}
      />
    </>
  );
}

/** Vencimientos editables (`due_dates_override`): vacío = los de la condición de pago. */
function DueDatesEditor({ dues, onChange, total, errors }: { dues: Due[]; onChange: (d: Due[]) => void; total: string; errors: Record<string, string> }) {
  const { t } = useTranslation('docs');
  const f = useCompanyFormat();
  const sum = sumDecimals(dues.map((d) => d.amount || '0'));
  const mismatch = dues.length > 0 && compareDecimal(sum, total) !== 0;
  return (
    <Stack gap="xs">
      <Group justify="space-between">
        <Text fw={600}>{t('invoices.installments')}</Text>
        <Button size="compact-sm" variant="default" leftSection={<IconPlus size={14} aria-hidden />} onClick={() => onChange([...dues, { key: `d${Date.now()}${dues.length}`, due_date: '', amount: '0' }])}>{t('invoices.addDue')}</Button>
      </Group>
      {dues.length === 0 && <Text size="sm" c="dimmed">{t('invoices.duesDefault')}</Text>}
      {dues.map((d, i) => (
        <Group key={d.key} align="flex-end" gap="sm">
          <DateField label={t('invoices.due')} value={d.due_date || null} onChange={(v) => onChange(dues.map((x) => (x.key === d.key ? { ...x, due_date: v ?? '' } : x)))} format={f.dateFormat} clearable={false} error={errors[`due_dates_override.${i}.due_date`]} />
          <DecimalInput label={t('invoices.amount')} value={d.amount} onValueChange={(v) => onChange(dues.map((x) => (x.key === d.key ? { ...x, amount: v } : x)))} min="0" error={errors[`due_dates_override.${i}.amount`]} />
          <ActionIcon variant="subtle" color="red" size="lg" aria-label={t('invoices.removeDue', { n: i + 1 })} onClick={() => onChange(dues.filter((x) => x.key !== d.key))}><IconTrash size={16} aria-hidden /></ActionIcon>
        </Group>
      ))}
      {mismatch && <Text size="sm" c="var(--erp-danger-fg)" role="alert">{t('invoices.duesMismatch', { sum: f.money(sum), total: f.money(total) })}</Text>}
    </Stack>
  );
}
