import { useMemo, useState } from 'react';
import { Alert, Anchor, Button, Group, Modal, Select, SimpleGrid, Stack, Text } from '@mantine/core';
import { IconCopy, IconDeviceFloppy, IconFileTypePdf, IconShoppingCart } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { companyApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { relatedApi } from '@/api/docs';
import { quotesApi, type QuoteIn, type QuoteOut } from '@/api/manual/sales';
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
import { dayjs, todayIn } from '@/shared/lib/dates';
import { useWarehouseOptions } from '@/modules/masterdata/lookups';
import { CommonFields, type CommonHeader } from '@/modules/purchases/CommonFields';
import { usePricesModeChange } from '@/modules/purchases/usePricesMode';
import { saleEditorToLineIn, saleLineToEditor, useSaleLookups, useSaleProductService } from './saleLines';

interface QuoteHeader extends CommonHeader { valid_until: string }

export function QuoteDetailPage() {
  const { id } = useParams();
  const { t: tc } = useTranslation();
  const q = useQuery({ queryKey: ['sales-quote', id], queryFn: () => quotesApi.get(id as string), enabled: !!id });
  if (!id) return <QuoteEditor key="new" doc={null} />;
  if (q.isLoading) return <FormSkeleton fields={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error ?? new Error(tc('errors.generic'))} onRetry={() => void q.refetch()} />;
  return <QuoteEditor key={`${q.data.id}:${q.data.version}`} doc={q.data} onReload={() => void q.refetch()} />;
}

function QuoteEditor({ doc, onReload }: { doc: QuoteOut | null; onReload?: () => void }) {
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
  const warehouses = useWarehouseOptions();
  const settings = useQuery({ queryKey: ['company', 'settings'], queryFn: companyApi.settings, enabled: can('core.company.view'), staleTime: 5 * 60_000 });
  const today = todayIn(me.active_company.timezone);
  const isNew = doc === null;
  const effective = doc ? doc.effective_status || doc.status : 'draft';
  const expired = effective === 'expired';
  const editable = isNew ? can('sales.quote.create') : doc.status === 'draft' && can('sales.quote.edit');

  const [header, setHeader] = useState<QuoteHeader>(() => ({
    partner_id: doc?.partner.partner_id ?? '',
    partner_label: doc ? `${doc.partner.code} · ${doc.partner.name}` : '',
    date: doc?.date ?? today,
    payment_term_id: doc?.payment_term_id ?? '',
    prices_include_tax: doc?.prices_include_tax ?? false,
    notes: doc?.notes ?? '',
    valid_until: doc?.valid_until ?? dayjs(today).add(30, 'day').format('YYYY-MM-DD'),
  }));
  const [lines, setLines] = useState<EditorLine[]>(() => (doc ? doc.lines.map((l) => saleLineToEditor(l, uomOpts)) : []));
  const snapshot = () => JSON.stringify({ header, lines: lines.map((l) => ({ ...l, key: '' })) });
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
  const [convertOpen, setConvertOpen] = useState(false);
  const [reopenOpen, setReopenOpen] = useState(false);
  const [reopenDate, setReopenDate] = useState(dayjs(today).add(30, 'day').format('YYYY-MM-DD'));
  const [convWh, setConvWh] = useState('');
  const [convDate, setConvDate] = useState('');
  const [convBusy, setConvBusy] = useState(false);
  const [convError, setConvError] = useState<string | null>(null);

  const invalidate = useMemo(() => [['sales-quotes'], ['sales-quote', doc?.id], ['related']] as const, [doc?.id]);
  const { busy, error, run } = useDocumentActions(invalidate);
  const totals = useMemo(() => computeTotals(lines, { pricesIncludeTax: header.prices_include_tax }), [lines, header.prices_include_tax]);
  const onPricesModeChange = usePricesModeChange(lines, header.prices_include_tax);
  const code = (c: string, params?: Record<string, unknown>) => tc(`errors.codes.${c}`, { defaultValue: tc('errors.invalidField'), ...(params ?? {}) });

  const save = async (): Promise<QuoteOut | null> => {
    setSaving(true);
    setErrors({});
    const body: QuoteIn = {
      partner_id: header.partner_id, date: header.date, valid_until: header.valid_until, prices_include_tax: header.prices_include_tax,
      payment_term_id: header.payment_term_id || null, notes: header.notes.trim() || null, lines: saleEditorToLineIn(lines),
    };
    try {
      const saved = doc ? await quotesApi.update(doc.id, { ...body, version: doc.version }) : await quotesApi.create(body);
      qc.setQueryData(['sales-quote', saved.id], saved);
      await qc.invalidateQueries({ queryKey: ['sales-quotes'] });
      if (!doc) void navigate(`/sales/quotes/${saved.id}`, { replace: true });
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
  const withSave = async <T,>(fn: (d: QuoteOut) => Promise<T>): Promise<T | undefined> => {
    if (!doc) return undefined;
    let cur = doc;
    if (dirty) {
      const s = await save();
      if (!s) return undefined;
      cur = s;
    }
    return fn(cur);
  };

  const noLines = lines.length === 0;
  const send: DocAction = {
    key: 'send', label: t('quotes.actions.send'), loading: busy === 'send', hidden: !doc || doc.status !== 'draft' || !can('sales.quote.edit'),
    disabled: noLines || !header.partner_id, disabledReason: noLines ? t('doc.noLines') : t('quotes.missing'),
    onClick: () => void withSave((d) => run('send', () => quotesApi.send(d.id, d.version), t('quotes.sent'))),
  };
  const accept: DocAction = {
    key: 'accept', label: t('quotes.actions.accept'), loading: busy === 'accept', hidden: !doc || doc.status !== 'sent' || expired || !can('sales.quote.edit'),
    onClick: () => void run('accept', () => quotesApi.accept(doc!.id, doc!.version), t('quotes.accepted')),
  };
  const convert: DocAction = {
    key: 'convert', label: t('quotes.actions.convert'), icon: <IconShoppingCart size={16} aria-hidden />, hidden: !doc || doc.status !== 'accepted' || !!doc.order_id || !can('sales.order.create'),
    onClick: () => setConvertOpen(true),
  };
  const reopen: DocAction = { key: 'reopen', label: t('quotes.actions.reopen'), hidden: !doc || !(expired || doc.status === 'sent') || !can('sales.quote.edit'), onClick: () => setReopenOpen(true) };
  const primary = doc?.status === 'draft' ? send : doc?.status === 'sent' && !expired ? accept : doc?.status === 'accepted' ? convert : expired ? reopen : undefined;
  const menu: DocAction[] = doc
    ? [
        ...(primary === reopen ? [] : [reopen]),
        { key: 'reject', label: t('quotes.actions.reject'), hidden: doc.status !== 'sent' || !can('sales.quote.edit'), onClick: () => void (async () => { if (await confirm({ title: t('quotes.rejectTitle'), message: t('quotes.rejectMessage'), confirmLabel: t('quotes.actions.reject') })) await run('reject', () => quotesApi.reject(doc.id, doc.version), t('quotes.rejected')); })() },
        { key: 'duplicate', label: t('quotes.actions.duplicate'), icon: <IconCopy size={16} aria-hidden />, hidden: !can('sales.quote.create'), onClick: () => void run('duplicate', () => quotesApi.duplicate(doc.id)).then((d) => d && navigate(`/sales/quotes/${d.id}`)) },
        { key: 'pdf', label: t('doc.pdf'), icon: <IconFileTypePdf size={16} aria-hidden />, onClick: () => window.open(quotesApi.pdfUrl(doc.id), '_blank', 'noopener') },
        { key: 'cancel', label: t('quotes.actions.cancel'), danger: true, hidden: !['draft', 'sent', 'accepted'].includes(doc.status) || !can('sales.quote.cancel'), onClick: () => void (async () => { if (await confirm({ title: t('quotes.cancelTitle'), message: t('quotes.cancelMessage'), confirmLabel: t('quotes.actions.cancel'), danger: true })) await run('cancel', () => quotesApi.cancel(doc.id, doc.version), t('quotes.cancelled')); })() },
      ]
    : [];
  const buttons: DocAction[] = [{ key: 'save', label: tc('actions.save'), icon: <IconDeviceFloppy size={16} aria-hidden />, loading: saving, hidden: !editable, disabled: !dirty && !isNew, onClick: () => void save() }];
  const shownTotals = editable ? totals : (doc?.totals ?? totals);

  const doConvert = async () => {
    if (!doc) return;
    setConvBusy(true);
    setConvError(null);
    try {
      const order = await quotesApi.convert(doc.id, { version: doc.version, warehouse_id: convWh || undefined, promised_date: convDate || undefined });
      await qc.invalidateQueries({ queryKey: ['sales-quotes'] });
      void navigate(`/sales/orders/${order.id}`);
    } catch (e) {
      setConvError(isApiError(e) ? code(e.code) : tc('errors.generic'));
    } finally {
      setConvBusy(false);
    }
  };

  return (
    <>
      <DocumentHeader
        back={{ label: t('quotes.title'), to: '/sales/quotes' }}
        typeLabel={t('quotes.type')}
        number={doc?.number}
        numberless={t('doc.draftSuffix')}
        cancelled={doc?.status === 'cancelled'}
        badges={doc && <DocStatusBadge status={effective} />}
        summary={[
          doc ? <Anchor key="p" component={Link} to={`/masters/customers/${doc.partner.partner_id}`}>{doc.partner.name}</Anchor> : (header.partner_label || t('quotes.noCustomer')),
          <DateText key="d" value={header.date} />,
          <span key="v">{t('quotes.validUntil')} <DateText value={header.valid_until} /></span>,
          <span key="t">{t('list.total')} <Money value={shownTotals.total} /></span>,
        ]}
        primary={primary}
        buttons={buttons}
        menu={menu}
        notice={doc && doc.status === 'sent' && !expired ? t('quotes.notice.sent') : doc?.status === 'accepted' ? t('quotes.notice.accepted') : undefined}
        error={error ?? (errors._general ? <Text size="sm">{errors._general}</Text> : undefined)}
        busy={busy !== null || saving}
      />
      {expired && doc && <Alert color="orange" role="status" mb="sm">{t('quotes.expiredNotice', { date: f.date(doc.valid_until) })}</Alert>}
      {doc?.order_id && <Alert color="blue" role="status" mb="sm">{t('quotes.convertedTo')} <Anchor component={Link} to={`/sales/orders/${doc.order_id}`}>{t('quotes.viewOrder')}</Anchor></Alert>}
      <DocumentLayout aside={doc ? <RelatedDocuments docType="sales_quote" docId={doc.id} fallback={doc.related} load={relatedApi.get} /> : undefined}>
        <CommonFields
          header={header}
          onChange={(p) => setHeader((h) => ({ ...h, ...p }))}
          onPricesModeChange={onPricesModeChange}
          readOnly={!editable}
          errors={errors}
          partnerLabel={t('list.customer')}
          partnerKind="customers"
          extra={<DateField label={t('quotes.validUntil')} required value={header.valid_until || null} onChange={(v) => setHeader((h) => ({ ...h, valid_until: v ?? '' }))} format={f.dateFormat} disabled={!editable} clearable={false} error={errors.valid_until} />}
        />
        <LinesEditor
          caption={t('lines.caption')} lines={lines} onChange={setLines} productService={service} taxOptions={taxRefs} uomOptions={uomOpts}
          pricesIncludeTax={header.prices_include_tax} currency={f.currency} readOnly={!editable} errors={errors}
        />
        <TotalsPanel totals={shownTotals} currency={f.currency} pricesIncludeTax={header.prices_include_tax} preview={editable} />
      </DocumentLayout>
      <ConflictDialog opened={conflict} onCancel={() => setConflict(false)} onReload={() => { setConflict(false); onReload?.(); }} />
      <Modal opened={convertOpen} onClose={() => setConvertOpen(false)} title={t('quotes.convertTitle', { number: doc?.number })} closeOnClickOutside={false}>
        <Stack>
          <Text size="sm">{t('quotes.convertMessage', { count: doc?.lines.length ?? 0 })}</Text>
          <SimpleGrid cols={2}>
            <Select label={t('orders.warehouse')} data={warehouses} value={convWh || null} onChange={(v) => setConvWh(v ?? '')} clearable placeholder={t('quotes.defaultWarehouse')} />
            <DateField label={t('orders.promised')} value={convDate || null} onChange={(v) => setConvDate(v ?? '')} format={f.dateFormat} />
          </SimpleGrid>
          {convError && <Alert color="red" role="alert">{convError}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setConvertOpen(false)} disabled={convBusy}>{tc('actions.cancel')}</Button>
            <Button onClick={() => void doConvert()} loading={convBusy}>{t('quotes.convertConfirm')}</Button>
          </Group>
        </Stack>
      </Modal>
      <Modal opened={reopenOpen} onClose={() => setReopenOpen(false)} title={t('quotes.reopenTitle')} closeOnClickOutside={false}>
        <Stack>
          <DateField label={t('quotes.validUntil')} required value={reopenDate || null} onChange={(v) => setReopenDate(v ?? '')} format={f.dateFormat} clearable={false} />
          <Group justify="flex-end">
            <Button variant="default" onClick={() => setReopenOpen(false)}>{tc('actions.cancel')}</Button>
            <Button disabled={!reopenDate} loading={busy === 'reopen'} onClick={() => void (async () => { if (doc) { await run('reopen', () => quotesApi.reopen(doc.id, doc.version, reopenDate), t('quotes.reopened')); setReopenOpen(false); } })()}>{t('quotes.actions.reopen')}</Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
