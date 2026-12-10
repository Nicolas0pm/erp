import { useMemo, useState } from 'react';
import { Alert, Anchor, Group, Select, Stack, Table, Text } from '@mantine/core';
import { IconCash, IconDeviceFloppy, IconFileTypePdf, IconReceiptRefund } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { companyApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { relatedApi } from '@/api/docs';
import { salesInvoicesApi, type CreditNoteIn, type SalesInvoiceIn, type SalesInvoiceOut } from '@/api/sales';
import { useSession } from '@/app/session-context';
import { ConflictDialog } from '@/shared/components/ConflictDialog';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { DateField } from '@/shared/components/DateFields';
import { ErrorState, FormSkeleton } from '@/shared/components/states';
import { DateText, Money } from '@/shared/components/ValueText';
import { computeTotals } from '@/shared/documents/calc';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { DocumentHeader, type DocAction } from '@/shared/documents/DocumentHeader';
import { DocumentLayout } from '@/shared/documents/DocumentLayout';
import { LinesEditor } from '@/shared/documents/LinesEditor';
import type { EditorLine } from '@/shared/documents/lineTypes';
import { RelatedDocuments } from '@/shared/documents/RelatedDocuments';
import { splitServerErrors } from '@/shared/documents/serverErrors';
import { TotalsPanel } from '@/shared/documents/TotalsPanel';
import { useDocumentActions } from '@/shared/documents/useDocumentActions';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { todayIn } from '@/shared/lib/dates';
import { compareDecimal } from '@/shared/lib/money';
import { CommonFields, type CommonHeader } from '@/modules/purchases/CommonFields';
import { usePricesModeChange } from '@/modules/purchases/usePricesMode';
import { CreditNoteDialog } from './CreditNoteDialog';
import { saleEditorToLineIn, saleLineToEditor, useSaleLookups, useSaleProductService } from './saleLines';

interface InvoiceHeader extends CommonHeader { due_date_override: string }

export function SalesInvoiceDetailPage() {
  const { id } = useParams();
  const { t: tc } = useTranslation();
  const q = useQuery({ queryKey: ['sales-invoice', id], queryFn: () => salesInvoicesApi.get(id as string), enabled: !!id });
  if (!id) return <InvoiceEditor key="new" doc={null} />;
  if (q.isLoading) return <FormSkeleton fields={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error ?? new Error(tc('errors.generic'))} onRetry={() => void q.refetch()} />;
  return <InvoiceEditor key={`${q.data.id}:${q.data.version}`} doc={q.data} onReload={() => void q.refetch()} />;
}

function InvoiceEditor({ doc, onReload }: { doc: SalesInvoiceOut | null; onReload?: () => void }) {
  const { t } = useTranslation('sales');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { me } = useSession();
  const { can } = usePermissions();
  const f = useCompanyFormat();
  const { taxRefs, allTaxRefs, uomOpts } = useSaleLookups();
  const service = useSaleProductService(allTaxRefs, uomOpts);
  const settings = useQuery({ queryKey: ['company', 'settings'], queryFn: companyApi.settings, enabled: can('core.company.view'), staleTime: 5 * 60_000 });
  const today = todayIn(me.active_company.timezone);
  const isNew = doc === null;
  const isCredit = doc?.type === 'credit_note';
  const editable = isNew ? can('sales.invoice.create') : doc.status === 'draft' && can('sales.invoice.edit');
  const payments = useQuery({ queryKey: ['sales-invoice', doc?.id, 'payments'], queryFn: () => salesInvoicesApi.payments(doc!.id), enabled: !!doc && doc.status === 'confirmed' });

  const [header, setHeader] = useState<InvoiceHeader>(() => ({
    partner_id: doc?.partner.partner_id ?? '', partner_label: doc ? `${doc.partner.code} · ${doc.partner.name}` : '', date: doc?.date ?? today,
    payment_term_id: doc?.payment_term_id ?? '', prices_include_tax: doc?.prices_include_tax ?? false, notes: doc?.notes ?? '', due_date_override: '',
  }));
  const [lines, setLines] = useState<EditorLine[]>(() => (doc ? doc.lines.map((l) => saleLineToEditor(l, uomOpts, {})) : []));
  const links = useMemo(() => Object.fromEntries((doc?.lines ?? []).map((l) => [l.id, { order_line_id: l.order_line_id, delivery_line_id: l.delivery_line_id }])), [doc]);
  const snapshot = () => JSON.stringify({ header, lines: lines.map((l) => ({ ...l, key: '' })) });
  const [initial] = useState(snapshot);
  const dirty = snapshot() !== initial;
  const [defaultsApplied, setDefaultsApplied] = useState(false);
  if (isNew && !defaultsApplied && (settings.data || !can('core.company.view'))) {
    setDefaultsApplied(true);
    if (settings.data) setHeader((h) => ({ ...h, prices_include_tax: settings.data.default_prices_include_tax, payment_term_id: h.payment_term_id || settings.data.default_payment_term_id || '' }));
  }

  const [serverErrors, setErrors] = useState<Record<string, string>>({});
  const [conflict, setConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const [creditOpen, setCreditOpen] = useState(false);
  const [seriesId, setSeriesId] = useState('');
  // La serie se elige al confirmar (solo si hay más de una activa para el tipo de documento).
  const seriesQ = useQuery({ queryKey: ['document-series'], queryFn: companyApi.series, enabled: !!doc && doc.status === 'draft' && can('core.company.view'), staleTime: 5 * 60_000 });
  const seriesOptions = (seriesQ.data ?? []).filter((s) => s.is_active && s.document_type === (isCredit ? 'sales_credit_note' : 'sales_invoice')).map((s) => ({ value: s.id, label: s.code }));
  const { busy, error, run } = useDocumentActions([['sales-invoices'], ['sales-invoice', doc?.id], ['sales-orders'], ['sales-order'], ['related']]);
  const totals = useMemo(() => computeTotals(lines, { pricesIncludeTax: header.prices_include_tax }), [lines, header.prices_include_tax]);
  const onPricesModeChange = usePricesModeChange(lines, header.prices_include_tax);

  // Rectificativa en borrador: solo cantidad y precio de las líneas existentes, sin superar los de la factura original.
  const creditDraft = isCredit && doc?.status === 'draft';
  const original = useQuery({ queryKey: ['sales-invoice', doc?.rectified_invoice?.id], queryFn: () => salesInvoicesApi.get(doc!.rectified_invoice!.id), enabled: creditDraft && !!doc?.rectified_invoice });
  const limitErrors = useMemo(() => {
    const out: Record<string, string> = {};
    if (!creditDraft || !original.data) return out;
    lines.forEach((l, i) => {
      const src = (doc?.lines ?? []).find((x) => x.id === l.id)?.rectified_line_id;
      const o = original.data.lines.find((x) => x.id === src);
      if (!o) return;
      if (compareDecimal(l.quantity || '0', o.quantity) > 0) out[`lines.${i}.quantity`] = t('creditNote.exceeds');
      if (compareDecimal(l.unit_price || '0', o.unit_price) > 0) out[`lines.${i}.unit_price`] = t('creditNote.priceExceeds');
    });
    return out;
  }, [creditDraft, original.data, lines, doc, t]);
  const errors = useMemo(() => ({ ...serverErrors, ...limitErrors }), [serverErrors, limitErrors]);
  const hasLimitErrors = Object.keys(limitErrors).length > 0;
  const code = (c: string, params?: Record<string, unknown>) => tc(`errors.codes.${c}`, { defaultValue: tc('errors.invalidField'), ...(params ?? {}) });

  const save = async (): Promise<SalesInvoiceOut | null> => {
    setSaving(true);
    setErrors({});
    const body: SalesInvoiceIn = {
      partner_id: header.partner_id, date: header.date, prices_include_tax: header.prices_include_tax, payment_term_id: header.payment_term_id || null,
      notes: header.notes.trim() || null, due_date_override: header.due_date_override || null, lines: saleEditorToLineIn(lines, links),
    };
    try {
      const saved = doc ? await salesInvoicesApi.update(doc.id, { ...body, version: doc.version }) : await salesInvoicesApi.create(body);
      qc.setQueryData(['sales-invoice', saved.id], saved);
      await qc.invalidateQueries({ queryKey: ['sales-invoices'] });
      if (!doc) void navigate(`/sales/invoices/${saved.id}`, { replace: true });
      return saved;
    } catch (e) {
      if (isApiError(e) && e.code === 'VERSION_CONFLICT') setConflict(true);
      else {
        const s = splitServerErrors(e, code);
        setErrors(Object.keys(s.fields).length ? s.fields : { _general: s.general ? code(s.general.code) : tc('errors.generic') });
      }
      return null;
    } finally {
      setSaving(false);
    }
  };

  const confirmInvoice = async () => {
    if (!doc) return;
    if (!(await confirm({
      title: t(isCredit ? 'invoices.confirmCreditTitle' : 'invoices.confirmTitle'), message: t('invoices.confirmMessage'),
      consequences: [t('invoices.confirmConsequence1'), t('invoices.confirmConsequence2')], confirmLabel: t('invoices.actions.confirm'),
    }))) return;
    let d = doc;
    if (dirty) {
      const s = await save();
      if (!s) return;
      d = s;
    }
    await run('confirm', () => salesInvoicesApi.confirm(d.id, d.version, seriesId || undefined), t('invoices.confirmed'));
  };
  const removeDraft = async () => {
    if (!doc) return;
    if (!(await confirm({ title: t('invoices.deleteTitle'), message: t('invoices.deleteMessage'), confirmLabel: t('invoices.actions.delete'), danger: true }))) return;
    const ok = await run('delete', () => salesInvoicesApi.remove(doc.id).then(() => true), t('invoices.deleted'));
    if (ok) void navigate('/sales/invoices');
  };

  const noLines = lines.length === 0;
  const residualPositive = !!doc && compareDecimal(doc.amount_residual, '0') > 0;
  const confirmAct: DocAction = {
    key: 'confirm', label: t('invoices.actions.confirm'), loading: busy === 'confirm', hidden: !doc || doc.status !== 'draft' || !can('sales.invoice.approve'),
    disabled: noLines || !header.partner_id || hasLimitErrors, disabledReason: hasLimitErrors ? t('creditNote.exceeds') : noLines ? t('doc.noLines') : t('quotes.missing'), onClick: () => void confirmInvoice(),
  };
  const payAct: DocAction = {
    key: 'pay', label: t('invoices.actions.collect'), icon: <IconCash size={16} aria-hidden />, hidden: !doc || doc.status !== 'confirmed' || isCredit || !residualPositive || !can(['treasury.payment.create', 'treasury.payment.create_inbound']),
    onClick: () => void navigate(`/treasury/payments/new?direction=inbound&partner_id=${doc?.partner.partner_id}&document_id=${doc?.id}`),
  };
  const shownTotals = editable ? totals : (doc?.totals ?? totals);
  const typeLabel = isCredit ? t('invoices.creditNoteType') : t('invoices.type1');

  return (
    <>
      <DocumentHeader
        back={{ label: t('invoices.title'), to: '/sales/invoices' }}
        typeLabel={typeLabel}
        number={doc?.number}
        numberless={t('doc.draftSuffix')}
        cancelled={doc?.status === 'cancelled'}
        badges={doc && (
          <Group gap={6}>
            <DocStatusBadge status={doc.status} />
            {doc.status === 'confirmed' && <><Text size="xs" c="dimmed">{t('invoices.paymentStatus')}:</Text><DocStatusBadge status={doc.payment_status} /></>}
          </Group>
        )}
        summary={[
          doc ? <Anchor key="p" component={Link} to={`/masters/customers/${doc.partner.partner_id}`}>{doc.partner.name}</Anchor> : (header.partner_label || t('quotes.noCustomer')),
          <DateText key="d" value={header.date} />,
          doc?.due_date ? <span key="v">{t('invoices.dueShort')} <DateText value={doc.due_date} /></span> : '',
          <span key="t">{t('list.total')} <Money value={shownTotals.total} /></span>,
          doc && doc.status === 'confirmed' ? <span key="r">{t('invoices.residual')} <Money value={doc.amount_residual} /></span> : '',
        ].filter((x) => x !== '')}
        primary={doc?.status === 'confirmed' ? payAct : confirmAct}
        buttons={[{ key: 'save', label: tc('actions.save'), icon: <IconDeviceFloppy size={16} aria-hidden />, loading: saving, hidden: !editable, disabled: (!dirty && !isNew) || hasLimitErrors, onClick: () => void save() }]}
        menu={doc ? [
          { key: 'credit', label: t('invoices.actions.creditNote'), icon: <IconReceiptRefund size={16} aria-hidden />, hidden: doc.status !== 'confirmed' || isCredit || !can('sales.invoice.create'), onClick: () => setCreditOpen(true) },
          { key: 'pdf', label: doc.status === 'draft' ? t('invoices.pdfDraft') : t('doc.pdf'), icon: <IconFileTypePdf size={16} aria-hidden />, onClick: () => window.open(salesInvoicesApi.pdfUrl(doc.id), '_blank', 'noopener') },
          { key: 'delete', label: t('invoices.actions.delete'), danger: true, hidden: doc.status !== 'draft' || !can('sales.invoice.edit'), onClick: () => void removeDraft() },
        ] : []}
        notice={doc?.status === 'confirmed' ? t(isCredit ? 'invoices.notice.creditConfirmed' : 'invoices.notice.confirmed') : undefined}
        error={error ?? (errors._general ? <Text size="sm">{errors._general}</Text> : undefined)}
        busy={busy !== null || saving}
      />
      {doc?.rectified_invoice && (
        <Alert color="blue" role="status" mb="sm">
          {t('invoices.rectifies')} <Anchor component={Link} to={`/sales/invoices/${doc.rectified_invoice.id}`}>{doc.rectified_invoice.number ?? t('invoices.draftNumber')}</Anchor>
          {doc.credit_reason ? ` · ${doc.credit_reason}` : ''}
        </Alert>
      )}
      {doc && !isCredit && compareDecimal(doc.amount_credited, '0') > 0 && (
        <Alert color="blue" role="status" mb="sm">{t('invoices.credited', { amount: f.money(doc.amount_credited) })}</Alert>
      )}
      <DocumentLayout aside={doc ? <RelatedDocuments docType="sales_invoice" docId={doc.id} fallback={doc.related} load={relatedApi.get} /> : undefined}>
        <CommonFields
          header={header}
          onChange={(p) => setHeader((h) => ({ ...h, ...p }))}
          onPricesModeChange={onPricesModeChange}
          readOnly={!editable}
          errors={errors}
          partnerLabel={t('list.customer')}
          partnerKind="customers"
          locked={creditDraft ? ['partner', 'paymentTerm', 'prices'] : []}
          extra={editable ? <DateField label={t('invoices.dueOverride')} value={header.due_date_override || null} onChange={(v) => setHeader((h) => ({ ...h, due_date_override: v ?? '' }))} format={f.dateFormat} error={errors.due_date_override} /> : undefined}
        />
        <LinesEditor
          caption={t('lines.caption')} lines={lines} onChange={setLines} productService={service} taxOptions={taxRefs} uomOptions={uomOpts}
          pricesIncludeTax={header.prices_include_tax} currency={f.currency} readOnly={!editable} errors={errors}
          restricted={creditDraft ? { fields: ['quantity', 'unit_price'] } : undefined}
        />
        {creditDraft && <Alert color="blue" role="status">{t('creditNote.draftRestrictions')}</Alert>}
        <TotalsPanel totals={shownTotals} currency={f.currency} pricesIncludeTax={header.prices_include_tax} preview={editable} />
        {doc?.status === 'draft' && seriesOptions.length > 1 && (
          <Select label={t('invoices.series')} description={t('invoices.seriesHint')} data={seriesOptions} value={seriesId || null} onChange={(v) => setSeriesId(v ?? '')} clearable maw={260} />
        )}
        {doc && doc.status === 'confirmed' && (
          <Group align="flex-start" gap="xl" wrap="wrap">
            <Stack gap="xs">
              <Text fw={600}>{t('invoices.installments')}</Text>
              <Table aria-label={t('invoices.installments')} miw={360}>
                <Table.Thead><Table.Tr><Table.Th>{t('invoices.due')}</Table.Th><Table.Th ta="right">{t('invoices.amount')}</Table.Th><Table.Th ta="right">{t('invoices.collected')}</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {doc.installments.map((i, n) => <Table.Tr key={n}><Table.Td><DateText value={i.due_date} /></Table.Td><Table.Td ta="right"><Money value={i.amount} /></Table.Td><Table.Td ta="right"><Money value={i.amount_paid} /></Table.Td></Table.Tr>)}
                </Table.Tbody>
              </Table>
            </Stack>
            <Stack gap="xs">
              <Text fw={600}>{t('invoices.payments')}</Text>
              {payments.isLoading && <Text size="sm" c="dimmed">{tc('states.loading')}</Text>}
              {payments.isError && <Text size="sm" c="var(--erp-danger-fg)" role="alert">{t('invoices.paymentsError')}</Text>}
              {payments.data?.length === 0 && <Text size="sm" c="dimmed">{t('invoices.noPayments')}</Text>}
              {(payments.data?.length ?? 0) > 0 && (
                <Table aria-label={t('invoices.payments')} miw={320}>
                  <Table.Tbody>
                    {payments.data?.map((p) => (
                      <Table.Tr key={p.payment.id}><Table.Td><Anchor component={Link} to={`/treasury/payments/${p.payment.id}`}>{p.payment.number ?? t('list.noNumber')}</Anchor></Table.Td><Table.Td><DateText value={p.date} /></Table.Td><Table.Td ta="right"><Money value={p.amount} /></Table.Td></Table.Tr>
                    ))}
                  </Table.Tbody>
                </Table>
              )}
            </Stack>
          </Group>
        )}
      </DocumentLayout>
      <ConflictDialog opened={conflict} onCancel={() => setConflict(false)} onReload={() => { setConflict(false); onReload?.(); }} />
      {doc && (
        <CreditNoteDialog
          invoice={doc} opened={creditOpen} onClose={() => setCreditOpen(false)}
          onSubmit={async (body: CreditNoteIn) => {
            const c = await salesInvoicesApi.creditNote(doc.id, body);
            await qc.invalidateQueries({ queryKey: ['sales-invoices'] });
            void navigate(`/sales/invoices/${c.id}`);
          }}
        />
      )}
    </>
  );
}
