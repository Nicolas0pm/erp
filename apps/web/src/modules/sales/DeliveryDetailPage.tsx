import { useState } from 'react';
import { Anchor, Group, Table, Text, TextInput } from '@mantine/core';
import { IconDeviceFloppy, IconFileInvoice, IconFileTypePdf } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { isApiError } from '@/api/http';
import { relatedApi } from '@/api/docs';
import { deliveriesApi, salesInvoicesApi, type DeliveryOut } from '@/api/manual/sales';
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

export function DeliveryDetailPage() {
  const { id = '' } = useParams();
  const q = useQuery({ queryKey: ['sales-delivery', id], queryFn: () => deliveriesApi.get(id) });
  if (q.isLoading) return <FormSkeleton fields={6} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  return <DeliveryEditor key={`${q.data.id}:${q.data.version}`} doc={q.data} onReload={() => void q.refetch()} />;
}

function DeliveryEditor({ doc, onReload }: { doc: DeliveryOut; onReload: () => void }) {
  const { t } = useTranslation('sales');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { me } = useSession();
  const { can } = usePermissions();
  const f = useCompanyFormat();
  const today = todayIn(me.active_company.timezone);
  const editable = doc.status === 'draft' && can('sales.delivery.edit');
  const [date, setDate] = useState(doc.date);
  const [notes, setNotes] = useState(doc.notes ?? '');
  const [qty, setQty] = useState<Record<string, string>>(() => Object.fromEntries(doc.lines.map((l) => [l.id, l.quantity])));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [conflict, setConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const [invoiceOpen, setInvoiceOpen] = useState(false);
  const [invDate, setInvDate] = useState(today);
  const dirty = date !== doc.date || notes !== (doc.notes ?? '') || doc.lines.some((l) => qty[l.id] !== l.quantity);
  const { busy, error, run } = useDocumentActions([['sales-deliveries'], ['sales-delivery', doc.id], ['sales-orders'], ['sales-order', doc.order.id], ['related'], ['stock']]);
  const code = (c: string, params?: Record<string, unknown>) => tc(`errors.codes.${c}`, { defaultValue: tc('errors.invalidField'), ...(params ?? {}) });

  const save = async (): Promise<DeliveryOut | null> => {
    setSaving(true);
    setErrors({});
    try {
      const saved = await deliveriesApi.update(doc.id, { version: doc.version, date, notes: notes.trim() || null, lines: doc.lines.map((l) => ({ order_line_id: l.order_line_id, quantity: qty[l.id] ?? l.quantity })) });
      qc.setQueryData(['sales-delivery', saved.id], saved);
      await qc.invalidateQueries({ queryKey: ['sales-deliveries'] });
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
    const products = new Set(doc.lines.map((l) => l.product.id)).size;
    if (!(await confirm({
      title: t('deliveries.validateTitle'),
      message: t('deliveries.validateMessage', { count: products, warehouse: doc.warehouse.name }),
      consequences: [t('deliveries.validateConsequence1'), t('deliveries.validateConsequence2')],
      confirmLabel: t('deliveries.actions.validate'),
    }))) return;
    let d = doc;
    if (dirty) {
      const s = await save();
      if (!s) return;
      d = s;
    }
    await run('validate', () => deliveriesApi.validate(d.id, d.version), t('deliveries.validated'));
  };

  const noQty = doc.lines.every((l) => compareDecimal(qty[l.id] || '0', '0') <= 0);
  const validateAct: DocAction = { key: 'validate', label: t('deliveries.actions.validate'), loading: busy === 'validate', hidden: doc.status !== 'draft' || !can('sales.delivery.approve'), disabled: noQty, disabledReason: t('deliveries.noQuantity'), onClick: () => void validate() };
  const invoiceAct: DocAction = { key: 'invoice', label: t('deliveries.actions.invoice'), icon: <IconFileInvoice size={16} aria-hidden />, hidden: doc.status !== 'validated' || !can('sales.invoice.create'), onClick: () => setInvoiceOpen(true) };

  return (
    <>
      <DocumentHeader
        back={{ label: t('deliveries.title'), to: '/sales/deliveries' }}
        typeLabel={t('deliveries.type')}
        number={doc.number}
        cancelled={doc.status === 'cancelled'}
        badges={<Group gap={6}><DocStatusBadge status={doc.status} /><Text size="sm" c="dimmed">{t('deliveries.fromOrder')} <Anchor component={Link} to={`/sales/orders/${doc.order.id}`}>{doc.order.number}</Anchor></Text></Group>}
        summary={[doc.partner.name, <DateText key="d" value={doc.date} />, doc.warehouse.name]}
        primary={doc.status === 'draft' ? validateAct : invoiceAct}
        buttons={[{ key: 'save', label: tc('actions.save'), icon: <IconDeviceFloppy size={16} aria-hidden />, loading: saving, hidden: !editable, disabled: !dirty, onClick: () => void save() }]}
        menu={[
          { key: 'pdf', label: t('deliveries.pdf'), icon: <IconFileTypePdf size={16} aria-hidden />, hidden: doc.status === 'cancelled', onClick: () => window.open(deliveriesApi.pdfUrl(doc.id), '_blank', 'noopener') },
          { key: 'pdfPrices', label: t('deliveries.pdfPrices'), icon: <IconFileTypePdf size={16} aria-hidden />, hidden: doc.status !== 'validated', onClick: () => window.open(deliveriesApi.pdfUrl(doc.id, true), '_blank', 'noopener') },
          { key: 'cancel', label: t('deliveries.actions.cancel'), danger: true, hidden: doc.status !== 'draft' || !can('sales.delivery.cancel'), onClick: () => void (async () => { if (await confirm({ title: t('deliveries.cancelTitle'), message: t('deliveries.cancelMessage'), confirmLabel: t('deliveries.actions.cancel'), danger: true })) await run('cancel', () => deliveriesApi.cancel(doc.id, doc.version), t('deliveries.cancelled')); })() },
        ]}
        notice={doc.status === 'validated' ? t('deliveries.notice.validated') : undefined}
        error={error ?? (errors._general ? <Text size="sm">{errors._general}</Text> : undefined)}
        busy={busy !== null || saving}
      />
      <DocumentLayout aside={<RelatedDocuments docType="sales_delivery" docId={doc.id} fallback={doc.related} load={relatedApi.get} />}>
        <Group align="flex-start" grow>
          <DateField label={t('fields.date')} required value={date || null} onChange={(v) => setDate(v ?? '')} format={f.dateFormat} disabled={!editable} clearable={false} error={errors.date} />
          <TextInput label={t('deliveries.notes')} value={notes} readOnly={!editable} onChange={(e) => setNotes(e.currentTarget.value)} error={errors.notes} />
        </Group>
        <Table aria-label={t('deliveries.linesCaption')} verticalSpacing={6}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th>#</Table.Th><Table.Th>{t('lines.product')}</Table.Th><Table.Th ta="right" w={170}>{t('deliveries.toDeliver')}</Table.Th><Table.Th>{t('lines.uom')}</Table.Th>
              {doc.lines.some((l) => l.unit_cost != null) && <Table.Th ta="right">{t('deliveries.unitCost')}</Table.Th>}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {doc.lines.map((l, i) => (
              <Table.Tr key={l.id}>
                <Table.Td>{i + 1}</Table.Td>
                <Table.Td>{`${l.product.sku} · ${l.product.name}`}</Table.Td>
                <Table.Td>
                  {editable ? <DecimalInput size="xs" aria-label={t('deliveries.qtyOf', { name: l.product.name })} value={qty[l.id] ?? ''} onValueChange={(v) => setQty((s) => ({ ...s, [l.id]: v }))} decimals={4} minDecimals={2} min="0" error={errors[`lines.${i}.quantity`]} /> : <Qty fixed value={l.quantity} />}
                </Table.Td>
                <Table.Td>{l.uom.code}</Table.Td>
                {doc.lines.some((x) => x.unit_cost != null) && <Table.Td ta="right">{l.unit_cost != null ? <Money value={l.unit_cost} decimals={4} /> : ''}</Table.Td>}
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </DocumentLayout>
      <ConflictDialog opened={conflict} onCancel={() => setConflict(false)} onReload={() => { setConflict(false); onReload(); }} />
      <GenerateDocumentDialog
        opened={invoiceOpen} onClose={() => setInvoiceOpen(false)} title={t('deliveries.invoiceDialog', { number: doc.number })} confirmLabel={t('orders.invoiceDialog.confirm')}
        loadKey={['sales-delivery', doc.id, 'invoice-lines']}
        load={async () => doc.lines.map((l) => ({ id: l.id, label: `${l.product.sku} · ${l.product.name}`, description: l.description, uom: l.uom.code, info: [l.quantity], pending: l.quantity }))}
        infoHeaders={[t('deliveries.delivered')]}
        extraInvalid={!invDate}
        extra={<DateField label={t('fields.date')} required value={invDate} onChange={(v) => setInvDate(v ?? '')} format={f.dateFormat} clearable={false} />}
        onSubmit={async (sel) => {
          const r = await salesInvoicesApi.generate({ source_type: 'delivery', source_ids: [doc.id], group_by_customer: false, date: invDate, lines: sel.map((s) => ({ source_line_id: s.line_id, quantity: s.quantity })) });
          await qc.invalidateQueries({ queryKey: ['sales-invoices'] });
          void navigate(`/sales/invoices/${r[0]?.id ?? ''}`);
        }}
      />
    </>
  );
}
