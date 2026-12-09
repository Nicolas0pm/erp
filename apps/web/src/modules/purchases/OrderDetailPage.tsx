import { useMemo, useState } from 'react';
import { Alert, Anchor, Group, Select, Text, TextInput } from '@mantine/core';
import { IconDeviceFloppy, IconFileInvoice, IconPackageImport } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { companyApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { ordersApi, receiptsApi, relatedApi, supplierInvoicesApi } from '@/api/manual/client';
import type { PurchaseOrderIn, PurchaseOrderOut } from '@/api/manual/types';
import { useSession } from '@/app/session-context';
import { ConflictDialog } from '@/shared/components/ConflictDialog';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { DateField } from '@/shared/components/DateFields';
import { ErrorState, FormSkeleton } from '@/shared/components/states';
import { Money, DateText } from '@/shared/components/ValueText';
import { computeTotals } from '@/shared/documents/calc';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { DocumentHeader, type DocAction } from '@/shared/documents/DocumentHeader';
import { DocumentLayout } from '@/shared/documents/DocumentLayout';
import { GenerateDocumentDialog } from '@/shared/documents/GenerateDocumentDialog';
import { LinesEditor } from '@/shared/documents/LinesEditor';
import { ReasonDialog } from '@/shared/documents/ReasonDialog';
import { RelatedDocuments } from '@/shared/documents/RelatedDocuments';
import { splitServerErrors } from '@/shared/documents/serverErrors';
import { TotalsPanel } from '@/shared/documents/TotalsPanel';
import { useDocumentActions } from '@/shared/documents/useDocumentActions';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { todayIn } from '@/shared/lib/dates';
import { useWarehouseOptions } from '@/modules/masterdata/lookups';
import { CommonFields, type CommonHeader } from './CommonFields';
import { editorToLineIn, lineOutToEditor, usePurchaseLookups, usePurchaseProductService } from './docLines';
import { usePricesModeChange } from './usePricesMode';
import type { EditorLine } from '@/shared/documents/lineTypes';

interface OrderHeader extends CommonHeader {
  warehouse_id: string;
  expected_date: string;
}

export function OrderDetailPage() {
  const { id } = useParams();
  const { t: tc } = useTranslation();
  const q = useQuery({ queryKey: ['purchase-order', id], queryFn: () => ordersApi.get(id as string), enabled: !!id });
  if (!id) return <OrderEditor key="new" doc={null} />;
  if (q.isLoading) return <FormSkeleton fields={8} />;
  if (q.isError || !q.data) return <ErrorState error={q.error ?? new Error(tc('errors.generic'))} onRetry={() => void q.refetch()} />;
  return <OrderEditor key={`${q.data.id}:${q.data.version}`} doc={q.data} onReload={() => void q.refetch()} />;
}

function OrderEditor({ doc, onReload }: { doc: PurchaseOrderOut | null; onReload?: () => void }) {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { me } = useSession();
  const { can } = usePermissions();
  const f = useCompanyFormat();
  const warehouses = useWarehouseOptions();
  const { taxRefs, allTaxRefs, uomOpts } = usePurchaseLookups();
  const service = usePurchaseProductService(allTaxRefs, uomOpts);
  const settings = useQuery({ queryKey: ['company', 'settings'], queryFn: companyApi.settings, enabled: can('core.company.view'), staleTime: 5 * 60_000 });
  const today = todayIn(me.active_company.timezone);

  const isNew = doc === null;
  const editable = (isNew ? can('purchasing.order.create') : doc.status === 'draft' && can('purchasing.order.edit'));

  const [header, setHeader] = useState<OrderHeader>(() => ({
    partner_id: doc?.partner.partner_id ?? '',
    partner_label: doc ? `${doc.partner.code} · ${doc.partner.name}` : '',
    date: doc?.date ?? today,
    payment_term_id: doc?.payment_term_id ?? '',
    prices_include_tax: doc?.prices_include_tax ?? false,
    notes: doc?.notes ?? '',
    warehouse_id: doc?.warehouse.id ?? '',
    expected_date: doc?.expected_date ?? '',
  }));
  const [lines, setLines] = useState<EditorLine[]>(() => (doc ? doc.lines.map((l) => lineOutToEditor(l, uomOpts)) : []));
  const snapshot = () => JSON.stringify({ header, lines: lines.map((l) => ({ ...l, key: '' })) });
  const [initial] = useState(snapshot);
  const dirty = snapshot() !== initial;

  // Valores por defecto de documento nuevo: modo de precios de la empresa y almacén por defecto.
  const [defaultsApplied, setDefaultsApplied] = useState(false);
  if (isNew && !defaultsApplied && (settings.data || !can('core.company.view'))) {
    setDefaultsApplied(true);
    if (settings.data) {
      setHeader((h) => ({
        ...h,
        prices_include_tax: settings.data.default_prices_include_tax,
        warehouse_id: h.warehouse_id || settings.data.default_warehouse_id || '',
        payment_term_id: h.payment_term_id || settings.data.default_payment_term_id || '',
      }));
    }
  }
  const warehouseId = header.warehouse_id || (warehouses.length === 1 ? (warehouses[0]?.value ?? '') : '');

  const [errors, setErrors] = useState<Record<string, string>>({});
  const [conflict, setConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [closeOpen, setCloseOpen] = useState(false);
  const [receiptOpen, setReceiptOpen] = useState(false);
  const [invoiceOpen, setInvoiceOpen] = useState(false);
  const [receiptDate, setReceiptDate] = useState(today);
  const [deliveryNote, setDeliveryNote] = useState('');
  const [invDate, setInvDate] = useState(today);
  const [invNumber, setInvNumber] = useState('');

  const invalidate = useMemo(() => [['purchase-orders'], ['purchase-order', doc?.id], ['related'], ['stock']] as const, [doc?.id]);
  const { busy, error, run } = useDocumentActions(invalidate);
  const totals = useMemo(() => computeTotals(lines, { pricesIncludeTax: header.prices_include_tax }), [lines, header.prices_include_tax]);
  const onPricesModeChange = usePricesModeChange(lines, header.prices_include_tax);

  const translateCode = (code: string, params?: Record<string, unknown>) => tc(`errors.codes.${code}`, { defaultValue: tc('errors.invalidField'), ...(params ?? {}) });

  const save = async (): Promise<PurchaseOrderOut | null> => {
    setSaving(true);
    setErrors({});
    const body: PurchaseOrderIn = {
      partner_id: header.partner_id,
      date: header.date,
      prices_include_tax: header.prices_include_tax,
      payment_term_id: header.payment_term_id || null,
      notes: header.notes.trim() || null,
      warehouse_id: warehouseId,
      expected_date: header.expected_date || null,
      lines: editorToLineIn(lines),
    };
    try {
      const saved = doc ? await ordersApi.update(doc.id, { ...body, version: doc.version }) : await ordersApi.create(body);
      qc.setQueryData(['purchase-order', saved.id], saved);
      await qc.invalidateQueries({ queryKey: ['purchase-orders'] });
      if (!doc) void navigate(`/purchases/orders/${saved.id}`, { replace: true });
      return saved;
    } catch (e) {
      if (isApiError(e) && e.code === 'VERSION_CONFLICT') setConflict(true);
      else {
        const s = splitServerErrors(e, translateCode);
        setErrors(s.fields);
        if (Object.keys(s.fields).length === 0 && s.general) setErrors({ _general: translateCode(s.general.code) });
      }
      return null;
    } finally {
      setSaving(false);
    }
  };

  /** Regla 3 de §5.3: con cambios sin guardar, la transición guarda primero y se cancela si falla. */
  const withSave = async <T,>(fn: (d: PurchaseOrderOut) => Promise<T>): Promise<T | undefined> => {
    if (!doc) return undefined;
    let current = doc;
    if (dirty) {
      const saved = await save();
      if (!saved) return undefined;
      current = saved;
    }
    return fn(current);
  };

  const hasReceipts = (doc?.lines ?? []).some((l) => Number(l.qty_received) > 0);
  const canReceive = !!doc && ['confirmed', 'received_partial'].includes(doc.status);
  const canInvoice = !!doc && ['confirmed', 'received_partial', 'received'].includes(doc.status);
  const noLines = lines.length === 0;
  const missing = !header.partner_id || !warehouseId;

  const confirmOrder: DocAction = {
    key: 'confirm', label: t('orders.actions.confirm'), loading: busy === 'confirm', hidden: !doc || doc.status !== 'draft' || !can('purchasing.order.approve'),
    disabled: noLines || missing, disabledReason: noLines ? t('doc.noLines') : t('orders.missing'),
    onClick: () => void (async () => {
      if (!(await confirm({ title: t('orders.confirmTitle'), message: t('orders.confirmMessage'), confirmLabel: t('orders.actions.confirm') }))) return;
      await withSave((d) => run('confirm', () => ordersApi.confirm(d.id, d.version), t('orders.confirmed')));
    })(),
  };
  const receive: DocAction = {
    key: 'receive', label: t('orders.actions.receive'), icon: <IconPackageImport size={16} aria-hidden />, hidden: !canReceive || !can('purchasing.receipt.create'),
    onClick: () => setReceiptOpen(true),
  };
  const invoiceAct: DocAction = {
    key: 'invoice', label: t('orders.actions.invoice'), icon: <IconFileInvoice size={16} aria-hidden />, hidden: !canInvoice || !can('purchasing.invoice.create'),
    onClick: () => setInvoiceOpen(true),
  };
  const primary = doc?.status === 'draft' ? confirmOrder : doc?.status === 'received' ? invoiceAct : receive;
  const menu: DocAction[] = doc
    ? [
        ...(doc.status === 'confirmed' || doc.status === 'received_partial' ? [invoiceAct] : []),
        { key: 'close', label: doc.status === 'received' ? t('orders.actions.close') : t('orders.actions.markReceived'), hidden: !['confirmed', 'received_partial', 'received'].includes(doc.status) || !can('purchasing.order.approve'), onClick: () => setCloseOpen(true) },
        { key: 'cancel', label: t('orders.actions.cancel'), danger: true, hidden: !['draft', 'confirmed'].includes(doc.status) || !can('purchasing.order.cancel'), disabled: hasReceipts, disabledReason: t('orders.cancelBlocked'), onClick: () => setCancelOpen(true) },
      ]
    : [];
  const buttons: DocAction[] = [
    { key: 'save', label: tc('actions.save'), icon: <IconDeviceFloppy size={16} aria-hidden />, loading: saving, hidden: !editable, disabled: !dirty && !isNew, onClick: () => void save() },
  ];

  const notice = doc && doc.status !== 'draft' ? t(`orders.notice.${doc.status}`, { defaultValue: '' }) : '';
  const shownTotals = editable ? totals : (doc?.totals ?? totals);

  return (
    <>
      <DocumentHeader
        back={{ label: t('orders.title'), to: '/purchases/orders' }}
        typeLabel={t('orders.type')}
        number={doc?.number}
        numberless={t('doc.draftSuffix')}
        cancelled={doc?.status === 'cancelled'}
        badges={doc && (
          <Group gap={6}>
            <DocStatusBadge status={doc.status} />
            {['confirmed', 'received_partial', 'received'].includes(doc.status) && (
              <>
                <Text size="xs" c="dimmed">{t('orders.receipt')}:</Text><DocStatusBadge status={doc.receipt_status} />
                <Text size="xs" c="dimmed">{t('orders.invoice')}:</Text><DocStatusBadge status={doc.invoice_status} />
              </>
            )}
          </Group>
        )}
        summary={[
          header.partner_label && doc ? <Anchor key="p" component={Link} to={`/masters/suppliers/${doc.partner.partner_id}`}>{doc.partner.name}</Anchor> : (header.partner_label || t('orders.noSupplier')),
          <DateText key="d" value={header.date} />,
          header.expected_date ? <span key="e">{t('orders.expected')} <DateText value={header.expected_date} /></span> : '',
          <span key="t">{t('list.total')} <Money value={shownTotals.total} /></span>,
        ].filter((x) => x !== '')}
        primary={primary}
        buttons={buttons}
        menu={menu}
        notice={notice || undefined}
        error={error ?? (errors._general ? <Text size="sm">{errors._general}</Text> : undefined)}
        busy={busy !== null || saving}
      />
      <DocumentLayout aside={doc ? <RelatedDocuments docType="purchase_order" docId={doc.id} fallback={doc.related} load={relatedApi.get} /> : undefined}>
        <CommonFields
          header={header}
          onChange={(p) => setHeader((h) => ({ ...h, ...p }))}
          onPricesModeChange={onPricesModeChange}
          readOnly={!editable}
          errors={errors}
          partnerLabel={t('orders.supplier')}
          extra={
            <>
              <Select label={t('orders.warehouse')} withAsterisk data={warehouses} value={warehouseId || null} onChange={(v) => setHeader((h) => ({ ...h, warehouse_id: v ?? '' }))} readOnly={!editable} error={errors.warehouse_id} allowDeselect={false} />
              <DateField label={t('orders.expected')} value={header.expected_date || null} onChange={(v) => setHeader((h) => ({ ...h, expected_date: v ?? '' }))} format={f.dateFormat} disabled={!editable} error={errors.expected_date} />
            </>
          }
        />
        {!editable && doc && doc.status === 'draft' && <Alert color="gray" role="status">{t('doc.noEditPermission')}</Alert>}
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
          trackingColumns={[{ key: 'received', label: t('orders.received') }, { key: 'invoiced', label: t('orders.invoiced') }]}
          errors={errors}
        />
        <TotalsPanel totals={shownTotals} currency={f.currency} pricesIncludeTax={header.prices_include_tax} preview={editable} />
      </DocumentLayout>

      <ConflictDialog opened={conflict} onCancel={() => setConflict(false)} onReload={() => { setConflict(false); onReload?.(); }} />
      <ReasonDialog
        opened={cancelOpen} title={t('orders.cancelTitle')} message={t('orders.cancelMessage')} confirmLabel={t('orders.actions.cancel')} danger loading={busy === 'cancel'}
        onClose={() => setCancelOpen(false)}
        onConfirm={(reason) => void (async () => { if (doc) { await run('cancel', () => ordersApi.cancel(doc.id, doc.version, reason), t('orders.cancelled')); setCancelOpen(false); } })()}
      />
      <ReasonDialog
        opened={closeOpen} title={t('orders.closeTitle')} message={t('orders.closeMessage')} confirmLabel={t('orders.actions.close')} loading={busy === 'close'}
        onClose={() => setCloseOpen(false)}
        onConfirm={(reason) => void (async () => { if (doc) { await run('close', () => ordersApi.close(doc.id, doc.version, reason), t('orders.closed')); setCloseOpen(false); } })()}
      />
      {doc && (
        <GenerateDocumentDialog
          opened={receiptOpen}
          onClose={() => setReceiptOpen(false)}
          title={t('orders.receiptDialog.title', { number: doc.number })}
          confirmLabel={t('orders.receiptDialog.confirm')}
          loadKey={['purchase-order', doc.id, 'pending', 'receipt']}
          load={async () => (await ordersApi.pendingLines(doc.id, 'receipt')).map((l) => ({ id: l.order_line_id, label: l.sku ? `${l.sku} · ${l.description}` : l.description, description: l.description, uom: uomOpts.find((u) => u.id === l.uom_id)?.code, info: [l.ordered, l.received ?? '0'], pending: l.pending }))}
          infoHeaders={[t('orders.ordered'), t('orders.received')]}
          extraInvalid={!receiptDate}
          extra={
            <Group grow align="flex-start">
              <DateField label={t('fields.date')} required value={receiptDate} onChange={(v) => setReceiptDate(v ?? '')} format={f.dateFormat} clearable={false} />
              <TextInput label={t('receipts.deliveryNote')} value={deliveryNote} onChange={(e) => setDeliveryNote(e.currentTarget.value)} />
            </Group>
          }
          onSubmit={async (sel) => {
            const r = await receiptsApi.create({ order_id: doc.id, date: receiptDate, supplier_delivery_note: deliveryNote.trim() || null, lines: sel.map((s) => ({ order_line_id: s.line_id, quantity: s.quantity })) });
            await qc.invalidateQueries({ queryKey: ['purchase-orders'] });
            void navigate(`/purchases/receipts/${r.id}`);
          }}
        />
      )}
      {doc && (
        <GenerateDocumentDialog
          opened={invoiceOpen}
          onClose={() => setInvoiceOpen(false)}
          title={t('orders.invoiceDialog.title', { number: doc.number })}
          confirmLabel={t('orders.invoiceDialog.confirm')}
          loadKey={['purchase-order', doc.id, 'pending', 'invoice']}
          load={async () => (await ordersApi.pendingLines(doc.id, 'invoice')).map((l) => ({ id: l.order_line_id, label: l.sku ? `${l.sku} · ${l.description}` : l.description, description: l.description, uom: uomOpts.find((u) => u.id === l.uom_id)?.code, info: [l.ordered, l.invoiced ?? '0'], pending: l.pending }))}
          infoHeaders={[t('orders.ordered'), t('orders.invoiced')]}
          extraInvalid={!invDate || invNumber.trim() === ''}
          extra={
            <Group grow align="flex-start">
              <TextInput label={t('invoices.supplierNumber')} withAsterisk value={invNumber} onChange={(e) => setInvNumber(e.currentTarget.value)} />
              <DateField label={t('fields.date')} required value={invDate} onChange={(v) => setInvDate(v ?? '')} format={f.dateFormat} clearable={false} />
            </Group>
          }
          onSubmit={async (sel) => {
            const inv = await supplierInvoicesApi.generate({ source_type: 'order', source_ids: [doc.id], lines: sel.map((s) => ({ source_line_id: s.line_id, quantity: s.quantity })), supplier_invoice_number: invNumber.trim(), date: invDate });
            await qc.invalidateQueries({ queryKey: ['purchase-orders'] });
            void navigate(`/purchases/invoices/${inv.id}`);
          }}
        />
      )}
    </>
  );
}
