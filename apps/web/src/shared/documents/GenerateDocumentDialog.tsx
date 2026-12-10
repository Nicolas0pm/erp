import { useState, type ReactNode } from 'react';
import { Alert, Button, Checkbox, Group, Loader, Modal, Stack, Table, Text } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { isApiError } from '@/api/http';
import { DecimalInput } from '@/shared/components/DecimalInputs';
import { ErrorState } from '@/shared/components/states';
import { compareDecimal } from '@/shared/lib/money';
import { errorMessage } from '@/shared/lib/errors';

export interface GenerateLine {
  /** Id de la línea de origen. */
  id: string;
  label: string;
  description?: string;
  uom?: string;
  /** Columnas informativas (pedido, recibido...) ya formateadas. */
  info: string[];
  pending: string;
  /** Si existe, la línea no se puede seleccionar (p. ej. servicios: "no se entregan"). */
  disabledReason?: string;
}

export interface GenerateSelection {
  line_id: string;
  quantity: string;
}

export interface GenerateDocumentDialogProps {
  opened: boolean;
  onClose: () => void;
  title: string;
  confirmLabel: string;
  /** Carga las líneas pendientes del origen. */
  load: () => Promise<GenerateLine[]>;
  loadKey: readonly unknown[];
  infoHeaders: string[];
  /** Campos extra del documento destino (fecha, albarán del proveedor...). `invalid` impide enviar. */
  extra?: ReactNode;
  extraInvalid?: boolean;
  /** Ejecuta la creación con las líneas elegidas. Lanza el error de la API para mostrarlo en el diálogo. */
  onSubmit: (selected: GenerateSelection[]) => Promise<unknown>;
}

/**
 * Asistente genérico para crear un documento destino desde las líneas pendientes de un origen
 * (recepción desde orden, factura desde orden/recepción; en la Fase C, albarán y factura de venta).
 * Cantidad a generar precargada con lo pendiente y limitada a ese máximo (QUANTITY_EXCEEDS_PENDING en vivo).
 */
export function GenerateDocumentDialog({ opened, onClose, title, confirmLabel, load, loadKey, infoHeaders, extra, extraInvalid, onSubmit }: GenerateDocumentDialogProps) {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const q = useQuery({ queryKey: loadKey, queryFn: load, enabled: opened, gcTime: 0 });
  // Solo se guardan los cambios del usuario; el resto se deriva de lo pendiente.
  const [qtyEdits, setQty] = useState<Record<string, string>>({});
  const [checkEdits, setChecked] = useState<Record<string, boolean>>({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const lines = q.data ?? [];
  const qty: Record<string, string> = Object.fromEntries(lines.map((l) => [l.id, qtyEdits[l.id] ?? l.pending]));
  const checked: Record<string, boolean> = Object.fromEntries(lines.map((l) => [l.id, checkEdits[l.id] ?? (compareDecimal(l.pending, '0') > 0 && !l.disabledReason)]));
  const over = (l: GenerateLine) => compareDecimal(qty[l.id] || '0', l.pending) > 0;
  const selected = lines.filter((l) => checked[l.id] && compareDecimal(qty[l.id] || '0', '0') > 0);
  const anyOver = selected.some(over);
  const allSelected = lines.length > 0 && lines.every((l) => checked[l.id]);

  const submit = async () => {
    setSubmitting(true);
    setError(null);
    try {
      await onSubmit(selected.map((l) => ({ line_id: l.id, quantity: qty[l.id] ?? l.pending })));
    } catch (e) {
      setError(isApiError(e) ? errorMessage(tc, e) : tc('errors.generic'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal opened={opened} onClose={onClose} title={title} size="xl" closeOnClickOutside={false}>
      <Stack gap="md">
        {q.isLoading && <Group role="status"><Loader size="sm" /><Text size="sm">{tc('states.loading')}</Text></Group>}
        {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
        {q.data && lines.length === 0 && <Alert color="gray" role="status">{t('generate.nothing')}</Alert>}
        {q.data && lines.length > 0 && (
          <Table aria-label={title} verticalSpacing={4}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th w={36}>
                  <Checkbox aria-label={t('generate.selectAll')} checked={allSelected} onChange={(e) => setChecked(Object.fromEntries(lines.map((l) => [l.id, e.currentTarget.checked])))} />
                </Table.Th>
                <Table.Th>{t('lines.product')}</Table.Th>
                {infoHeaders.map((h) => <Table.Th key={h} ta="right">{h}</Table.Th>)}
                <Table.Th ta="right">{t('generate.pending')}</Table.Th>
                <Table.Th ta="right" w={150}>{t('generate.toGenerate')}</Table.Th>
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {lines.map((l) => (
                <Table.Tr key={l.id}>
                  <Table.Td><Checkbox aria-label={t('generate.selectLine', { name: l.label })} disabled={!!l.disabledReason} checked={!!checked[l.id]} onChange={(e) => setChecked((c) => ({ ...c, [l.id]: e.currentTarget.checked }))} /></Table.Td>
                  <Table.Td><Text size="sm">{l.label}</Text>{l.description && l.description !== l.label && <Text size="xs" c="dimmed">{l.description}</Text>}{l.disabledReason && <Text size="xs" c="dimmed">{l.disabledReason}</Text>}</Table.Td>
                  {l.info.map((v, i) => <Table.Td key={i} ta="right" className="erp-num">{v}</Table.Td>)}
                  <Table.Td ta="right" className="erp-num">{l.pending}{l.uom ? ` ${l.uom}` : ''}</Table.Td>
                  <Table.Td>
                    <DecimalInput
                      size="xs"
                      aria-label={t('generate.quantityOf', { name: l.label })}
                      value={qty[l.id] ?? ''}
                      onValueChange={(v) => setQty((s) => ({ ...s, [l.id]: v }))}
                      decimals={4}
                      minDecimals={2}
                      min="0"
                      error={over(l) ? t('generate.exceeds') : undefined}
                      disabled={!checked[l.id] || !!l.disabledReason}
                    />
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        )}
        {extra}
        {error && <Alert color="red" role="alert">{error}</Alert>}
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} disabled={submitting}>{tc('actions.cancel')}</Button>
          <Button
            onClick={() => void submit()}
            loading={submitting}
            disabled={selected.length === 0 || anyOver || !!extraInvalid}
            title={selected.length === 0 ? t('generate.nothingToGenerate') : undefined}
          >
            {confirmLabel}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
