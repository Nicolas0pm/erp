import { useState } from 'react';
import { Alert, Button, Group, Modal, SegmentedControl, Stack, Table, Text, Textarea } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { isApiError } from '@/api/http';
import type { CreditNoteIn, SalesInvoiceOut } from '@/api/manual/sales';
import { DecimalInput } from '@/shared/components/DecimalInputs';
import { compareDecimal } from '@/shared/lib/money';
import { errorMessage } from '@/shared/lib/errors';

export interface CreditNoteDialogProps {
  invoice: SalesInvoiceOut;
  opened: boolean;
  onClose: () => void;
  onSubmit: (body: CreditNoteIn) => Promise<unknown>;
}

/** Rectificativa total o parcial: motivo obligatorio y, en parcial, cantidad a abonar por línea (máximo lo facturado). */
export function CreditNoteDialog({ invoice, opened, onClose, onSubmit }: CreditNoteDialogProps) {
  const { t } = useTranslation('sales');
  const { t: tc } = useTranslation();
  const [reason, setReason] = useState('');
  const [mode, setMode] = useState<'full' | 'partial'>('full');
  const [qty, setQty] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const q = (id: string, max: string) => (qty[id] ?? max) || '0';
  const over = invoice.lines.some((l) => compareDecimal(q(l.id, l.quantity), l.quantity) > 0);
  const lines = invoice.lines.filter((l) => compareDecimal(q(l.id, l.quantity), '0') > 0);
  const valid = reason.trim().length >= 3 && (mode === 'full' || (lines.length > 0 && !over));

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await onSubmit({ reason: reason.trim(), mode, ...(mode === 'partial' ? { lines: lines.map((l) => ({ invoice_line_id: l.id, quantity: q(l.id, l.quantity) })) } : {}) });
    } catch (e) {
      setError(isApiError(e) ? errorMessage(tc, e) : tc('errors.generic'));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal opened={opened} onClose={onClose} title={t('creditNote.title', { number: invoice.number })} size="lg" closeOnClickOutside={false}>
      <Stack gap="md">
        <Text size="sm">{t('creditNote.message')}</Text>
        <Textarea label={t('creditNote.reason')} description={t('creditNote.reasonHint')} withAsterisk value={reason} onChange={(e) => setReason(e.currentTarget.value)} autosize minRows={2} data-autofocus />
        <SegmentedControl aria-label={t('creditNote.mode')} value={mode} onChange={(v) => setMode(v as 'full' | 'partial')} data={[{ value: 'full', label: t('creditNote.full') }, { value: 'partial', label: t('creditNote.partial') }]} />
        {mode === 'partial' && (
          <Table aria-label={t('creditNote.linesCaption')} verticalSpacing={4}>
            <Table.Thead><Table.Tr><Table.Th>{t('lines.product')}</Table.Th><Table.Th ta="right">{t('creditNote.invoiced')}</Table.Th><Table.Th ta="right" w={150}>{t('creditNote.toCredit')}</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {invoice.lines.map((l) => (
                <Table.Tr key={l.id}>
                  <Table.Td>{l.description}</Table.Td>
                  <Table.Td ta="right" className="erp-num">{l.quantity}</Table.Td>
                  <Table.Td>
                    <DecimalInput size="xs" aria-label={t('creditNote.qtyOf', { name: l.description })} value={q(l.id, l.quantity)} onValueChange={(v) => setQty((s) => ({ ...s, [l.id]: v }))} decimals={4} minDecimals={2} min="0" error={compareDecimal(q(l.id, l.quantity), l.quantity) > 0 ? t('creditNote.exceeds') : undefined} />
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
        {error && <Alert color="red" role="alert">{error}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} disabled={busy}>{tc('actions.cancel')}</Button>
          <Button onClick={() => void submit()} loading={busy} disabled={!valid}>{t('creditNote.create')}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
