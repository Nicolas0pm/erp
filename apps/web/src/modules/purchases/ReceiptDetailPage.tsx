import { useState } from 'react';
import { Anchor, Group, Table, Text, TextInput } from '@mantine/core';
import { IconDeviceFloppy, IconFileInvoice } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import Big from 'big.js';
import { Link, useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { productsApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { ordersApi, receiptsApi, relatedApi, supplierInvoicesApi } from '@/api/manual/client';
import type { ReceiptOut } from '@/api/manual/types';
import { useSession } from '@/app/session-context';
import { ConflictDialog } from '@/shared/components/ConflictDialog';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { DateField } from '@/shared/components/DateFields';
import { DecimalInput } from '@/shared/components/DecimalInputs';
import { ErrorState, FormSkeleton } from '@/shared/components/states';
import { DateText, Money, Qty } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { DocumentHeader, type DocAction } from '@/shared/documents/DocumentHeader';
import { DocumentLayout } from '@/shared/documents/DocumentLayout';
import { GenerateDocumentDialog } from '@/shared/documents/GenerateDocumentDialog';
import { RelatedDocuments } from '@/shared/documents/RelatedDocuments';
import { splitServerErrors } from '@/shared/documents/serverErrors';
import { useDocumentActions } from '@/shared/documents/useDocumentActions';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { todayIn } from '@/shared/lib/dates';
import { compareDecimal } from '@/shared/lib/money';

export function ReceiptDetailPage() {
  const { id = '' } = useParams();
  const q = useQuery({ queryKey: ['purchase-receipt', id], queryFn: () => receiptsApi.get(id) });
  if (q.isLoading) return <FormSkeleton fields={6} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  return <ReceiptEditor key={`${q.data.id}:${q.data.version}`} doc={q.data} onReload={() => void q.refetch()} />;
}

function ReceiptEditor({ doc, onReload }: { doc: ReceiptOut; onReload: () => void }) {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { can } = usePermissions();
  const { me } = useSession();
  const f = useCompanyFormat();
  const today = todayIn(me.active_company.timezone);
  const editable = doc.status === 'draft' && can('purchasing.receipt.edit');
  // Pedida y pendiente salen de la orden (la línea de recepción solo trae la cantidad recibida).
  const order = useQuery({ queryKey: ['purchase-order', doc.order.id], queryFn: () => ordersApi.get(doc.order.id), enabled: can('purchasing.order.view') });
  const orderLine = (id: string) => order.data?.lines.find((x) => x.id === id);

  const [date, setDate] = useState(doc.date);
  const [note, setNote] = useState(doc.supplier_delivery_note ?? '');
  const [qty, setQty] = useState<Record<string, string>>(() => Object.fromEntries(doc.lines.map((l) => [l.id, l.quantity])));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [conflict, setConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const [scan, setScan] = useState('');
  const [scanError, setScanError] = useState<string | null>(null);
  const [invoiceOpen, setInvoiceOpen] = useState(false);
  const [invDate, setInvDate] = useState(today);
  const [invNumber, setInvNumber] = useState('');

  const dirty = date !== doc.date || note !== (doc.supplier_delivery_note ?? '') || doc.lines.some((l) => qty[l.id] !== l.quantity);
  const { busy, error, run } = useDocumentActions([['purchase-receipts'], ['purchase-receipt', doc.id], ['purchase-orders'], ['purchase-order', doc.order.id], ['related'], ['stock']]);
  const code = (c: string, params?: Record<string, unknown>) => tc(`errors.codes.${c}`, { defaultValue: tc('errors.invalidField'), ...(params ?? {}) });

  const save = async (): Promise<ReceiptOut | null> => {
    setSaving(true);
    setErrors({});
    try {
      const saved = await receiptsApi.update(doc.id, {
        version: doc.version, date, supplier_delivery_note: note.trim() || null,
        lines: doc.lines.map((l) => ({ order_line_id: l.order_line_id, quantity: qty[l.id] ?? l.quantity })),
      });
      qc.setQueryData(['purchase-receipt', saved.id], saved);
      await qc.invalidateQueries({ queryKey: ['purchase-receipts'] });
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

  const validate = async () => {
    const products = new Set(doc.lines.map((l) => l.product?.id).filter(Boolean)).size;
    if (!(await confirm({
      title: t('receipts.validateTitle'),
      message: t('receipts.validateMessage', { count: products, warehouse: doc.warehouse.name }),
      consequences: [t('receipts.validateConsequence1'), t('receipts.validateConsequence2')],
      confirmLabel: t('receipts.actions.validate'),
    }))) return;
    let d = doc;
    if (dirty) {
      const saved = await save();
      if (!saved) return;
      d = saved;
    }
    await run('validate', () => receiptsApi.validate(d.id, d.version), t('receipts.validated'));
  };
  const cancel = async () => {
    if (!(await confirm({ title: t('receipts.cancelTitle'), message: t('receipts.cancelMessage'), confirmLabel: t('receipts.actions.cancel'), danger: true }))) return;
    await run('cancel', () => receiptsApi.cancel(doc.id, doc.version), t('receipts.cancelled'));
  };

  const onScan = async () => {
    const c = scan.trim();
    if (!c) return;
    setScanError(null);
    try {
      const p = await productsApi.lookup(c);
      const line = doc.lines.find((l) => l.product?.id === p.id);
      if (!line) setScanError(t('receipts.scanNotInReceipt', { code: c }));
      else setQty((s) => ({ ...s, [line.id]: new Big(s[line.id] || '0').plus(1).toString() }));
    } catch {
      setScanError(t('lines.codeNotFound', { code: c }));
    }
    setScan('');
  };

  const noQty = doc.lines.every((l) => compareDecimal(qty[l.id] || '0', '0') <= 0);
  const validateAct: DocAction = {
    key: 'validate', label: t('receipts.actions.validate'), loading: busy === 'validate', hidden: doc.status !== 'draft' || !can('purchasing.receipt.approve'),
    disabled: noQty, disabledReason: t('receipts.noQuantity'), onClick: () => void validate(),
  };
  const invoiceAct: DocAction = {
    key: 'invoice', label: t('receipts.actions.invoice'), icon: <IconFileInvoice size={16} aria-hidden />, hidden: doc.status !== 'validated' || !can('purchasing.invoice.create'),
    onClick: () => setInvoiceOpen(true),
  };

  return (
    <>
      <DocumentHeader
        back={{ label: t('receipts.title'), to: '/purchases/receipts' }}
        typeLabel={t('receipts.type')}
        number={doc.number}
        numberless={t('doc.draftSuffix')}
        cancelled={doc.status === 'cancelled'}
        badges={<Group gap={6}><DocStatusBadge status={doc.status} /><Text size="sm" c="dimmed">{t('receipts.fromOrder')} <Anchor component={Link} to={`/purchases/orders/${doc.order.id}`}>{doc.order.number}</Anchor></Text></Group>}
        summary={[doc.partner.name, <DateText key="d" value={doc.date} />, doc.warehouse.name]}
        primary={doc.status === 'draft' ? validateAct : invoiceAct}
        buttons={[{ key: 'save', label: tc('actions.save'), icon: <IconDeviceFloppy size={16} aria-hidden />, loading: saving, hidden: !editable, disabled: !dirty, onClick: () => void save() }]}
        menu={[{ key: 'cancel', label: t('receipts.actions.cancel'), danger: true, hidden: doc.status !== 'draft' || !can('purchasing.receipt.cancel'), onClick: () => void cancel() }]}
        notice={doc.status === 'validated' ? t('receipts.notice.validated') : undefined}
        error={error ?? (errors._general ? <Text size="sm">{errors._general}</Text> : undefined)}
        busy={busy !== null || saving}
      />
      <DocumentLayout aside={<RelatedDocuments docType="purchase_receipt" docId={doc.id} fallback={doc.related} load={relatedApi.get} />}>
        <Group align="flex-start" grow>
          <TextInput label={t('receipts.deliveryNote')} value={note} readOnly={!editable} onChange={(e) => setNote(e.currentTarget.value)} error={errors.supplier_delivery_note} />
          <DateField label={t('fields.date')} required value={date || null} onChange={(v) => setDate(v ?? '')} format={f.dateFormat} disabled={!editable} clearable={false} error={errors.date} />
        </Group>
        {editable && (
          <TextInput
            label={t('receipts.scan')}
            description={t('receipts.scanHint')}
            value={scan}
            onChange={(e) => setScan(e.currentTarget.value)}
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void onScan(); } }}
            error={scanError}
            maw={420}
          />
        )}
        <Table aria-label={t('receipts.linesCaption')} verticalSpacing={6}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>#</Table.Th><Table.Th>{t('lines.product')}</Table.Th>
              <Table.Th ta="right">{t('receipts.ordered')}</Table.Th><Table.Th ta="right">{t('generate.pending')}</Table.Th>
              <Table.Th ta="right" w={160}>{t('receipts.receivedNow')}</Table.Th><Table.Th>{t('lines.uom')}</Table.Th>
              <Table.Th ta="right">{t('receipts.unitCost')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {doc.lines.map((l, i) => (
              <Table.Tr key={l.id}>
                <Table.Td>{i + 1}</Table.Td>
                <Table.Td>{`${l.product.sku} · ${l.product.name}`}</Table.Td>
                <Table.Td ta="right">{orderLine(l.order_line_id) ? <Qty fixed value={orderLine(l.order_line_id)?.quantity ?? '0'} /> : ''}</Table.Td>
                <Table.Td ta="right">{orderLine(l.order_line_id) ? <Qty fixed value={new Big(orderLine(l.order_line_id)?.quantity ?? '0').minus(orderLine(l.order_line_id)?.qty_received ?? '0').toString()} /> : ''}</Table.Td>
                <Table.Td>
                  {editable ? (
                    <DecimalInput size="xs" aria-label={t('receipts.receivedNowOf', { name: l.product.name })} value={qty[l.id] ?? ''} onValueChange={(v) => setQty((s) => ({ ...s, [l.id]: v }))} decimals={4} minDecimals={2} min="0" error={errors[`lines.${i}.quantity`]} />
                  ) : <Qty fixed value={l.quantity} />}
                </Table.Td>
                <Table.Td>{l.uom.code}</Table.Td>
                <Table.Td ta="right"><Money value={l.unit_cost} decimals={4} /></Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
        <Text size="xs" c="dimmed">{t('receipts.costNote')}</Text>
      </DocumentLayout>
      <ConflictDialog opened={conflict} onCancel={() => setConflict(false)} onReload={() => { setConflict(false); onReload(); }} />
      <GenerateDocumentDialog
        opened={invoiceOpen}
        onClose={() => setInvoiceOpen(false)}
        title={t('receipts.invoiceDialog.title', { number: doc.number })}
        confirmLabel={t('orders.invoiceDialog.confirm')}
        loadKey={['purchase-receipt', doc.id, 'invoice-lines']}
        load={async () => doc.lines.map((l) => ({ id: l.id, label: `${l.product.sku} · ${l.product.name}`, description: l.description, uom: l.uom.code, info: [l.quantity], pending: l.quantity }))}
        infoHeaders={[t('receipts.received')]}
        extraInvalid={!invDate || invNumber.trim() === ''}
        extra={
          <Group grow align="flex-start">
            <TextInput label={t('invoices.supplierNumber')} withAsterisk value={invNumber} onChange={(e) => setInvNumber(e.currentTarget.value)} />
            <DateField label={t('fields.date')} required value={invDate} onChange={(v) => setInvDate(v ?? '')} format={f.dateFormat} clearable={false} />
          </Group>
        }
        onSubmit={async (sel) => {
          const inv = await supplierInvoicesApi.generate({ source_type: 'receipt', source_ids: [doc.id], lines: sel.map((s) => ({ source_line_id: s.line_id, quantity: s.quantity })), supplier_invoice_number: invNumber.trim(), date: invDate });
          await qc.invalidateQueries({ queryKey: ['supplier-invoices'] });
          void navigate(`/purchases/invoices/${inv.id}`);
        }}
      />
    </>
  );
}
