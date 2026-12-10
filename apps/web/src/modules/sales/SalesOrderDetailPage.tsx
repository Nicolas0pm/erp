import { useMemo, useState } from 'react';
import { Alert, Anchor, Button, Group, SegmentedControl, Select, Text } from '@mantine/core';
import { IconDeviceFloppy, IconFileInvoice, IconFileTypePdf, IconTruckDelivery } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router';
import Big from 'big.js';
import { useTranslation } from 'react-i18next';
import { companyApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { relatedApi } from '@/api/docs';
import { deliveriesApi, salesInvoicesApi, salesOrdersApi, type SalesOrderIn, type SalesOrderOut } from '@/api/manual/sales';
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
import { GenerateDocumentDialog } from '@/shared/documents/GenerateDocumentDialog';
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
import { compareDecimal } from '@/shared/lib/money';
import { useWarehouseOptions } from '@/modules/masterdata/lookups';
import { CommonFields, type CommonHeader } from '@/modules/purchases/CommonFields';
import { usePricesModeChange } from '@/modules/purchases/usePricesMode';
import { AvailabilityPanel } from './AvailabilityPanel';
import { saleEditorToLineIn, saleLineToEditor, useSaleLookups, useSaleProductService } from './saleLines';

interface OrderHeader extends CommonHeader { warehouse_id: string; promised_date: string }

export function SalesOrderDetailPage() {
  const { id } = useParams();
  const { t: tc } = useTranslation();
  const q = useQuery({ queryKey: ['sales-order', id], queryFn: () => salesOrdersApi.get(id as string), enabled: !!id });
  if (!id) return <OrderEditor key="new" doc={null} />;
  if (q.isLoading) return <FormSkeleton fields={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error ?? new Error(tc('errors.generic'))} onRetry={() => void q.refetch()} />;
  return <OrderEditor key={`${q.data.id}:${q.data.version}`} doc={q.data} onReload={() => void q.refetch()} />;
}

function OrderEditor({ doc, onReload }: { doc: SalesOrderOut | null; onReload?: () => void }) {
  const { t } = useTranslation('sales');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { me } = useSession();
  const { can } = usePermissions();
  const f = useCompanyFormat();
  const warehouses = useWarehouseOptions();
  const { taxRefs, allTaxRefs, uomOpts } = useSaleLookups();
  const service = useSaleProductService(allTaxRefs, uomOpts);
  const settings = useQuery({ queryKey: ['company', 'settings'], queryFn: companyApi.settings, enabled: can('core.company.view'), staleTime: 5 * 60_000 });
  const today = todayIn(me.active_company.timezone);
  const isNew = doc === null;
  const editable = isNew ? can('sales.order.create') : doc.status === 'draft' && can('sales.order.edit');

  const [header, setHeader] = useState<OrderHeader>(() => ({
    partner_id: doc?.partner.partner_id ?? '', partner_label: doc ? `${doc.partner.code} · ${doc.partner.name}` : '', date: doc?.date ?? today,
    payment_term_id: doc?.payment_term_id ?? '', prices_include_tax: doc?.prices_include_tax ?? false, notes: doc?.notes ?? '',
    warehouse_id: doc?.warehouse.id ?? '', promised_date: doc?.promised_date ?? '',
  }));
  const [lines, setLines] = useState<EditorLine[]>(() => (doc ? doc.lines.map((l) => saleLineToEditor(l, uomOpts)) : []));
  const snapshot = () => JSON.stringify({ header, lines: lines.map((l) => ({ ...l, key: '' })) });
  const [initial] = useState(snapshot);
  const dirty = snapshot() !== initial;
  const [defaultsApplied, setDefaultsApplied] = useState(false);
  if (isNew && !defaultsApplied && (settings.data || !can('core.company.view'))) {
    setDefaultsApplied(true);
    if (settings.data) setHeader((h) => ({ ...h, prices_include_tax: settings.data.default_prices_include_tax, warehouse_id: h.warehouse_id || settings.data.default_warehouse_id || '', payment_term_id: h.payment_term_id || settings.data.default_payment_term_id || '' }));
  }
  const warehouseId = header.warehouse_id || (warehouses.length === 1 ? (warehouses[0]?.value ?? '') : '');
  const warehouseName = warehouses.find((w) => w.value === warehouseId)?.label ?? doc?.warehouse.name ?? '';

  const [errors, setErrors] = useState<Record<string, string>>({});
  const [conflict, setConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [deliveryOpen, setDeliveryOpen] = useState(false);
  const [invoiceOpen, setInvoiceOpen] = useState(false);
  const [docDate, setDocDate] = useState(today);
  const [policy, setPolicy] = useState<'delivered' | 'ordered'>('delivered');

  const invalidate = useMemo(() => [['sales-orders'], ['sales-order', doc?.id], ['related'], ['stock']] as const, [doc?.id]);
  const { busy, error, run } = useDocumentActions(invalidate);
  const totals = useMemo(() => computeTotals(lines, { pricesIncludeTax: header.prices_include_tax }), [lines, header.prices_include_tax]);
  const onPricesModeChange = usePricesModeChange(lines, header.prices_include_tax);
  const code = (c: string, params?: Record<string, unknown>) => tc(`errors.codes.${c}`, { defaultValue: tc('errors.invalidField'), ...(params ?? {}) });

  const save = async (): Promise<SalesOrderOut | null> => {
    setSaving(true);
    setErrors({});
    const body: SalesOrderIn = {
      partner_id: header.partner_id, date: header.date, prices_include_tax: header.prices_include_tax, payment_term_id: header.payment_term_id || null,
      notes: header.notes.trim() || null, warehouse_id: warehouseId, promised_date: header.promised_date || null, lines: saleEditorToLineIn(lines),
    };
    try {
      const saved = doc ? await salesOrdersApi.update(doc.id, { ...body, version: doc.version }) : await salesOrdersApi.create(body);
      qc.setQueryData(['sales-order', saved.id], saved);
      await qc.invalidateQueries({ queryKey: ['sales-orders'] });
      if (!doc) void navigate(`/sales/orders/${saved.id}`, { replace: true });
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
  const withSave = async <T,>(fn: (d: SalesOrderOut) => Promise<T>): Promise<T | undefined> => {
    if (!doc) return undefined;
    let cur = doc;
    if (dirty) {
      const s = await save();
      if (!s) return undefined;
      cur = s;
    }
    return fn(cur);
  };

  const active = !!doc && doc.status === 'confirmed';
  const shortLines = (doc?.lines ?? []).filter((l) => l.deliverable && compareDecimal(l.qty_reserved, new Big(l.quantity).minus(l.qty_delivered).toString()) < 0);
  const noLines = lines.length === 0;
  const missing = !header.partner_id || !warehouseId;
  const hasDeliveriesOrInvoices = (doc?.lines ?? []).some((l) => compareDecimal(l.qty_delivered, '0') > 0 || compareDecimal(l.qty_invoiced, '0') > 0);

  const confirmAct: DocAction = {
    key: 'confirm', label: t('orders.actions.confirm'), loading: busy === 'confirm', hidden: !doc || doc.status !== 'draft' || !can('sales.order.approve'),
    disabled: noLines || missing, disabledReason: noLines ? t('doc.noLines') : t('orders.missing'),
    onClick: () => void (async () => {
      if (!(await confirm({ title: t('orders.confirmTitle'), message: t('orders.confirmMessage'), consequences: [t('orders.confirmConsequence')], confirmLabel: t('orders.actions.confirm') }))) return;
      await withSave((d) => run('confirm', () => salesOrdersApi.confirm(d.id, d.version), t('orders.confirmed')));
    })(),
  };
  const deliver: DocAction = { key: 'deliver', label: t('orders.actions.deliver'), icon: <IconTruckDelivery size={16} aria-hidden />, hidden: !active || !can('sales.delivery.create'), onClick: () => setDeliveryOpen(true) };
  const invoice: DocAction = { key: 'invoice', label: t('orders.actions.invoice'), icon: <IconFileInvoice size={16} aria-hidden />, hidden: !active || !can('sales.invoice.create'), onClick: () => setInvoiceOpen(true) };
  const menu: DocAction[] = doc ? [
    invoice,
    { key: 'reserve', label: t('orders.actions.reserve'), hidden: !active || !can('sales.order.edit'), onClick: () => void run('reserve', () => salesOrdersApi.reserve(doc.id, doc.version), t('orders.reserved')) },
    { key: 'pdf', label: t('doc.pdf'), icon: <IconFileTypePdf size={16} aria-hidden />, onClick: () => window.open(salesOrdersApi.pdfUrl(doc.id), '_blank', 'noopener') },
    { key: 'cancel', label: t('orders.actions.cancel'), danger: true, hidden: !['draft', 'confirmed'].includes(doc.status) || !can('sales.order.cancel'), disabled: hasDeliveriesOrInvoices, disabledReason: t('orders.cancelBlocked'), onClick: () => setCancelOpen(true) },
  ] : [];
  const buttons: DocAction[] = [{ key: 'save', label: tc('actions.save'), icon: <IconDeviceFloppy size={16} aria-hidden />, loading: saving, hidden: !editable, disabled: !dirty && !isNew, onClick: () => void save() }];
  const shownTotals = editable ? totals : (doc?.totals ?? totals);
  const showTracking = !!doc && doc.status !== 'draft';

  return (
    <>
      <DocumentHeader
        back={{ label: t('orders.title'), to: '/sales/orders' }}
        typeLabel={t('orders.type')}
        number={doc?.number}
        numberless={t('doc.draftSuffix')}
        cancelled={doc?.status === 'cancelled'}
        badges={doc && (
          <Group gap={6}>
            <DocStatusBadge status={doc.status} />
            {showTracking && doc.status !== 'cancelled' && <><Text size="xs" c="dimmed">{t('orders.delivery')}:</Text><DocStatusBadge status={doc.delivery_status} /><Text size="xs" c="dimmed">{t('orders.invoicing')}:</Text><DocStatusBadge status={doc.invoice_status} /></>}
          </Group>
        )}
        summary={[
          doc ? <Anchor key="p" component={Link} to={`/masters/customers/${doc.partner.partner_id}`}>{doc.partner.name}</Anchor> : (header.partner_label || t('quotes.noCustomer')),
          <DateText key="d" value={header.date} />,
          header.promised_date ? <span key="e">{t('orders.promised')} <DateText value={header.promised_date} /></span> : '',
          <span key="t">{t('list.total')} <Money value={shownTotals.total} /></span>,
        ].filter((x) => x !== '')}
        primary={doc?.status === 'draft' ? confirmAct : deliver}
        buttons={buttons}
        menu={menu}
        error={error ?? (errors._general ? <Text size="sm">{errors._general}</Text> : undefined)}
        busy={busy !== null || saving}
      />
      {active && shortLines.length > 0 && (
        <Alert color="orange" role="alert" mb="sm" title={t('orders.shortReservation', { count: shortLines.length })}>
          <Group gap="sm">
            <Text size="sm">{shortLines.map((l) => `${l.description}: ${t('orders.reservedOf', { reserved: f.money(l.qty_reserved), total: f.money(l.quantity) })}`).join(' · ')}</Text>
            {can('sales.order.edit') && <Button size="compact-sm" variant="default" loading={busy === 'reserve'} onClick={() => doc && void run('reserve', () => salesOrdersApi.reserve(doc.id, doc.version), t('orders.reserved'))}>{t('orders.actions.reserve')}</Button>}
          </Group>
        </Alert>
      )}
      <DocumentLayout aside={doc ? <RelatedDocuments docType="sales_order" docId={doc.id} fallback={doc.related} load={relatedApi.get} /> : undefined}>
        <CommonFields
          header={header}
          onChange={(p) => setHeader((h) => ({ ...h, ...p }))}
          onPricesModeChange={onPricesModeChange}
          readOnly={!editable}
          errors={errors}
          partnerLabel={t('list.customer')}
          partnerKind="customers"
          extra={
            <>
              <Select label={t('orders.warehouse')} withAsterisk data={warehouses} value={warehouseId || null} onChange={(v) => setHeader((h) => ({ ...h, warehouse_id: v ?? '' }))} readOnly={!editable} error={errors.warehouse_id} allowDeselect={false} />
              <DateField label={t('orders.promised')} value={header.promised_date || null} onChange={(v) => setHeader((h) => ({ ...h, promised_date: v ?? '' }))} format={f.dateFormat} disabled={!editable} error={errors.promised_date} />
            </>
          }
        />
        <LinesEditor
          caption={t('lines.caption')} lines={lines} onChange={setLines} productService={service} taxOptions={taxRefs} uomOptions={uomOpts}
          pricesIncludeTax={header.prices_include_tax} currency={f.currency} readOnly={!editable} errors={errors}
          trackingColumns={showTracking ? [{ key: 'reserved', label: t('orders.reservedCol') }, { key: 'delivered', label: t('orders.deliveredCol') }, { key: 'invoiced', label: t('orders.invoicedCol') }] : []}
        />
        {(editable || doc?.status === 'confirmed') && <AvailabilityPanel lines={lines} warehouseId={warehouseId} warehouseName={warehouseName} />}
        <TotalsPanel totals={shownTotals} currency={f.currency} pricesIncludeTax={header.prices_include_tax} preview={editable} />
      </DocumentLayout>
      <ConflictDialog opened={conflict} onCancel={() => setConflict(false)} onReload={() => { setConflict(false); onReload?.(); }} />
      <ReasonDialog
        opened={cancelOpen} title={t('orders.cancelTitle')} message={t('orders.cancelMessage')} confirmLabel={t('orders.actions.cancel')} danger loading={busy === 'cancel'}
        onClose={() => setCancelOpen(false)}
        onConfirm={(reason) => void (async () => { if (doc) { await run('cancel', () => salesOrdersApi.cancel(doc.id, doc.version, reason), t('orders.cancelled')); setCancelOpen(false); } })()}
      />
      {doc && (
        <GenerateDocumentDialog
          opened={deliveryOpen} onClose={() => setDeliveryOpen(false)} title={t('orders.deliveryDialog.title', { number: doc.number })} confirmLabel={t('orders.deliveryDialog.confirm')}
          loadKey={['sales-order', doc.id, 'pending', 'delivery']}
          load={async () => (await salesOrdersApi.pendingLines(doc.id, 'delivery')).map((l) => ({
            id: l.order_line_id, label: l.sku ? `${l.sku} · ${l.description}` : l.description, description: l.description, uom: uomOpts.find((u) => u.id === l.uom_id)?.code,
            info: [l.ordered, l.delivered, l.reserved], pending: l.pending,
            disabledReason: doc.lines.find((x) => x.id === l.order_line_id)?.deliverable === false ? t('orders.serviceNotDeliverable') : undefined,
          }))}
          infoHeaders={[t('orders.orderedCol'), t('orders.deliveredCol'), t('orders.reservedCol')]}
          extraInvalid={!docDate}
          extra={<DateField label={t('fields.date')} required value={docDate} onChange={(v) => setDocDate(v ?? '')} format={f.dateFormat} clearable={false} />}
          onSubmit={async (sel) => {
            const d = await deliveriesApi.create({ order_id: doc.id, date: docDate, lines: sel.map((s) => ({ order_line_id: s.line_id, quantity: s.quantity })) });
            await qc.invalidateQueries({ queryKey: ['sales-orders'] });
            void navigate(`/sales/deliveries/${d.id}`);
          }}
        />
      )}
      {doc && (
        <GenerateDocumentDialog
          opened={invoiceOpen} onClose={() => setInvoiceOpen(false)} title={t('orders.invoiceDialog.title', { number: doc.number })} confirmLabel={t('orders.invoiceDialog.confirm')}
          loadKey={['sales-order', doc.id, 'pending', 'invoice']}
          load={async () => (await salesOrdersApi.pendingLines(doc.id, 'invoice')).map((l) => ({
            id: l.order_line_id, label: l.sku ? `${l.sku} · ${l.description}` : l.description, description: l.description, uom: uomOpts.find((u) => u.id === l.uom_id)?.code,
            info: [l.ordered, l.delivered, l.invoiced], pending: l.pending,
          }))}
          infoHeaders={[t('orders.orderedCol'), t('orders.deliveredCol'), t('orders.invoicedCol')]}
          extraInvalid={!docDate}
          extra={
            <Group align="flex-end">
              <DateField label={t('fields.date')} required value={docDate} onChange={(v) => setDocDate(v ?? '')} format={f.dateFormat} clearable={false} />
              <SegmentedControl aria-label={t('orders.policy')} value={policy} onChange={(v) => setPolicy(v as 'delivered' | 'ordered')} data={[{ value: 'delivered', label: t('orders.policyDelivered') }, { value: 'ordered', label: t('orders.policyOrdered') }]} />
            </Group>
          }
          onSubmit={async (sel) => {
            const r = await salesInvoicesApi.generate({ source_type: 'order', source_ids: [doc.id], invoice_policy: policy, group_by_customer: false, date: docDate, lines: sel.map((s) => ({ source_line_id: s.line_id, quantity: s.quantity })) });
            await qc.invalidateQueries({ queryKey: ['sales-orders'] });
            void navigate(`/sales/invoices/${r[0]?.id ?? ''}`);
          }}
        />
      )}
    </>
  );
}
