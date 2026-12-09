import { useState } from 'react';
import { ActionIcon, Group, Select, SimpleGrid, Table, Text, TextInput, Textarea } from '@mantine/core';
import { IconArrowDown, IconArrowUp, IconDeviceFloppy, IconTrash } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import Big from 'big.js';
import { useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { productsApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { adjustmentsApi, relatedApi, stockApi } from '@/api/manual/client';
import type { AdjustmentIn, AdjustmentOut } from '@/api/manual/types';
import { useSession } from '@/app/session-context';
import { ConflictDialog } from '@/shared/components/ConflictDialog';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { DateField } from '@/shared/components/DateFields';
import { DecimalInput, MoneyInput } from '@/shared/components/DecimalInputs';
import { ErrorState, FormSkeleton } from '@/shared/components/states';
import { Qty, DateText } from '@/shared/components/ValueText';
import { DocStatusBadge } from '@/shared/documents/DocStatusBadge';
import { DocumentHeader, type DocAction } from '@/shared/documents/DocumentHeader';
import { DocumentLayout } from '@/shared/documents/DocumentLayout';
import type { LineProductService } from '@/shared/documents/lineTypes';
import { ProductCombobox } from '@/shared/documents/ProductCombobox';
import { RelatedDocuments } from '@/shared/documents/RelatedDocuments';
import { splitServerErrors } from '@/shared/documents/serverErrors';
import { useDocumentActions } from '@/shared/documents/useDocumentActions';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { todayIn } from '@/shared/lib/dates';
import { compareDecimal } from '@/shared/lib/money';
import { useWarehouseOptions } from '@/modules/masterdata/lookups';

interface AdjLine {
  key: string;
  id?: string;
  product_id: string;
  label: string;
  delta: string;
  unit_cost: string;
  note: string;
}

let seq = 0;
const nextKey = () => `adj-${(seq += 1)}`;

const productService: Pick<LineProductService, 'search' | 'lookup'> = {
  search: async (q) => (await productsApi.list({ page: 1, page_size: 20, q, filters: { is_active: 'true', type: 'storable' } })).items.map((p) => ({ id: p.id, sku: p.sku, name: p.name })),
  lookup: async (code) => {
    try {
      const p = await productsApi.lookup(code);
      return { id: p.id, sku: p.sku, name: p.name };
    } catch (e) {
      if (isApiError(e) && e.status === 404) return null;
      throw e;
    }
  },
};

export function AdjustmentDetailPage() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ['adjustment', id], queryFn: () => adjustmentsApi.get(id as string), enabled: !!id });
  if (!id) return <AdjustmentEditor key="new" doc={null} />;
  if (q.isLoading) return <FormSkeleton fields={5} />;
  if (q.isError || !q.data) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  return <AdjustmentEditor key={`${q.data.id}:${q.data.version}`} doc={q.data} onReload={() => void q.refetch()} />;
}

function AdjustmentEditor({ doc, onReload }: { doc: AdjustmentOut | null; onReload?: () => void }) {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { me } = useSession();
  const { can } = usePermissions();
  const f = useCompanyFormat();
  const warehouses = useWarehouseOptions();
  const isNew = doc === null;
  const editable = isNew ? can('inventory.adjustment.create') : doc.status === 'draft' && can('inventory.adjustment.edit');

  const [warehouseId, setWarehouseId] = useState(doc?.warehouse.id ?? '');
  const [date, setDate] = useState(doc?.date ?? todayIn(me.active_company.timezone));
  const [reason, setReason] = useState(doc?.reason ?? '');
  const [lines, setLines] = useState<AdjLine[]>(() =>
    (doc?.lines ?? []).map((l) => ({ key: nextKey(), id: l.id, product_id: l.product_id, label: l.product ? `${l.product.sku} · ${l.product.name}` : '', delta: l.quantity_delta, unit_cost: l.unit_cost ?? '', note: l.note ?? '' })),
  );
  const snapshot = () => JSON.stringify({ warehouseId, date, reason, lines: lines.map((l) => ({ ...l, key: '' })) });
  const [initial] = useState(snapshot);
  const dirty = snapshot() !== initial;
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [conflict, setConflict] = useState(false);
  const [saving, setSaving] = useState(false);
  const { busy, error, run } = useDocumentActions([['adjustments'], ['adjustment', doc?.id], ['stock'], ['related']]);
  const code = (c: string, params?: Record<string, unknown>) => tc(`errors.codes.${c}`, { defaultValue: tc('errors.invalidField'), ...(params ?? {}) });

  const patch = (key: string, p: Partial<AdjLine>) => setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...p } : l)));
  const move = (i: number, dir: -1 | 1) =>
    setLines((ls) => {
      const j = i + dir;
      const a = ls[i];
      const b = ls[j];
      if (!a || !b) return ls;
      const n = [...ls];
      n[i] = b;
      n[j] = a;
      return n;
    });

  const entries = lines.filter((l) => l.delta && compareDecimal(l.delta, '0') > 0).reduce((s, l) => s.plus(l.delta), new Big(0));
  const exits = lines.filter((l) => l.delta && compareDecimal(l.delta, '0') < 0).reduce((s, l) => s.plus(l.delta), new Big(0));
  const reasonOk = reason.trim().length >= 3;
  const linesOk = lines.length > 0 && lines.every((l) => l.delta !== '' && compareDecimal(l.delta, '0') !== 0);

  const save = async (): Promise<AdjustmentOut | null> => {
    setSaving(true);
    setErrors({});
    const body: AdjustmentIn = {
      warehouse_id: warehouseId, date, reason: reason.trim(),
      lines: lines.map((l) => ({ ...(l.id ? { id: l.id } : {}), product_id: l.product_id, quantity_delta: l.delta, unit_cost: l.unit_cost || null, note: l.note.trim() || null })),
    };
    try {
      const saved = doc ? await adjustmentsApi.update(doc.id, { ...body, version: doc.version }) : await adjustmentsApi.create(body);
      qc.setQueryData(['adjustment', saved.id], saved);
      await qc.invalidateQueries({ queryKey: ['adjustments'] });
      if (!doc) void navigate(`/inventory/adjustments/${saved.id}`, { replace: true });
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

  const confirmAdjustment = async () => {
    if (!doc) return;
    const ok = await confirm({
      title: t('adjustments.confirmTitle'),
      message: t('adjustments.confirmMessage', { entries: f.money(entries.toString()), exits: f.money(exits.abs().toString()) }),
      consequences: [t('adjustments.confirmConsequence')],
      confirmLabel: t('adjustments.actions.confirm'),
    });
    if (!ok) return;
    let d = doc;
    if (dirty) {
      const saved = await save();
      if (!saved) return;
      d = saved;
    }
    await run('confirm', () => adjustmentsApi.confirm(d.id, d.version), t('adjustments.confirmed'));
  };
  const cancel = async () => {
    if (!doc) return;
    if (!(await confirm({ title: t('adjustments.cancelTitle'), message: t('adjustments.cancelMessage'), confirmLabel: t('adjustments.actions.cancel'), danger: true }))) return;
    await run('cancel', () => adjustmentsApi.cancel(doc.id, doc.version), t('adjustments.cancelled'));
  };

  const confirmAct: DocAction = {
    key: 'confirm', label: t('adjustments.actions.confirm'), loading: busy === 'confirm', hidden: !doc || doc.status !== 'draft' || !can('inventory.adjustment.approve'),
    disabled: !reasonOk || !linesOk || !warehouseId, disabledReason: !reasonOk ? t('adjustments.reasonRequired') : t('adjustments.linesRequired'), onClick: () => void confirmAdjustment(),
  };
  const generated = doc?.related ?? [];

  return (
    <>
      <DocumentHeader
        back={{ label: t('adjustments.title'), to: '/inventory/adjustments' }}
        typeLabel={t('adjustments.type')}
        number={doc?.number}
        numberless={t('doc.draftSuffix')}
        cancelled={doc?.status === 'cancelled'}
        badges={doc && <DocStatusBadge status={doc.status} />}
        summary={[warehouses.find((w) => w.value === warehouseId)?.label ?? doc?.warehouse.name ?? '', <DateText key="d" value={date} />].filter((x) => x !== '')}
        primary={confirmAct}
        buttons={[{ key: 'save', label: tc('actions.save'), icon: <IconDeviceFloppy size={16} aria-hidden />, loading: saving, hidden: !editable, disabled: !dirty && !isNew, onClick: () => void save() }]}
        menu={[{ key: 'cancel', label: t('adjustments.actions.cancel'), danger: true, hidden: !doc || doc.status !== 'draft' || !can('inventory.adjustment.cancel'), onClick: () => void cancel() }]}
        notice={doc?.status === 'confirmed' ? t('adjustments.notice.confirmed') : undefined}
        error={error ?? (errors._general ? <Text size="sm">{errors._general}</Text> : undefined)}
        busy={busy !== null || saving}
      />
      <DocumentLayout aside={doc && (generated.length > 0 || doc.status === 'confirmed') ? <RelatedDocuments docType="inventory_adjustment" docId={doc.id} fallback={generated} load={relatedApi.get} /> : undefined}>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <Select label={t('inventory.warehouse')} withAsterisk data={warehouses} value={warehouseId || null} onChange={(v) => setWarehouseId(v ?? '')} readOnly={!editable || (!isNew && lines.length > 0)} allowDeselect={false} error={errors.warehouse_id} />
          <DateField label={t('fields.date')} required value={date || null} onChange={(v) => setDate(v ?? '')} format={f.dateFormat} disabled={!editable} clearable={false} error={errors.date} />
        </SimpleGrid>
        <Textarea label={t('adjustments.reason')} description={t('adjustments.reasonHint')} withAsterisk value={reason} readOnly={!editable} onChange={(e) => setReason(e.currentTarget.value)} autosize minRows={2} error={errors.reason ?? (editable && reason !== '' && !reasonOk ? t('adjustments.reasonRequired') : undefined)} />
        <div style={{ overflowX: 'auto' }}>
          <Table aria-label={t('adjustments.linesCaption')} verticalSpacing={4}>
            <Table.Thead>
              <Table.Tr>
                <Table.Th>#</Table.Th><Table.Th>{t('lines.product')}</Table.Th>
                <Table.Th ta="right">{t('adjustments.onHandToday')}</Table.Th><Table.Th ta="right" w={150}>{t('adjustments.delta')}</Table.Th>
                <Table.Th ta="right">{t('adjustments.after')}</Table.Th><Table.Th w={140}>{t('adjustments.unitCost')}</Table.Th><Table.Th>{t('adjustments.note')}</Table.Th>
                {editable && <Table.Th><span className="visually-hidden">{t('lines.actions')}</span></Table.Th>}
              </Table.Tr>
            </Table.Thead>
            <Table.Tbody>
              {lines.map((l, i) => (
                <AdjustmentRow key={l.key} line={l} index={i} warehouseId={warehouseId} editable={editable} errors={errors} patch={patch} move={move}
                  isLast={i === lines.length - 1} remove={() => setLines((ls) => ls.filter((x) => x.key !== l.key))} />
              ))}
              {editable && (
                <Table.Tr>
                  <Table.Td c="dimmed">{lines.length + 1}</Table.Td>
                  <Table.Td colSpan={7}>
                    <ProductCombobox
                      service={productService}
                      ariaLabel={t('lines.addProduct')}
                      placeholder={warehouseId ? t('lines.addHint') : t('adjustments.pickWarehouseFirst')}
                      disabled={!warehouseId}
                      onPick={(h) => setLines((ls) => [...ls, { key: nextKey(), product_id: h.id, label: `${h.sku} · ${h.name}`, delta: '', unit_cost: '', note: '' }])}
                    />
                  </Table.Td>
                </Table.Tr>
              )}
            </Table.Tbody>
          </Table>
        </div>
        <Group gap="lg" aria-label={t('adjustments.summary')}>
          <Text size="sm">{t('adjustments.entries')}: <b>+<Qty fixed value={entries.toString()} /></b></Text>
          <Text size="sm">{t('adjustments.exits')}: <b>−<Qty fixed value={exits.abs().toString()} /></b></Text>
        </Group>
      </DocumentLayout>
      <ConflictDialog opened={conflict} onCancel={() => setConflict(false)} onReload={() => { setConflict(false); onReload?.(); }} />
    </>
  );
}

interface RowProps {
  line: AdjLine;
  index: number;
  isLast: boolean;
  warehouseId: string;
  editable: boolean;
  errors: Record<string, string>;
  patch: (key: string, p: Partial<AdjLine>) => void;
  move: (i: number, dir: -1 | 1) => void;
  remove: () => void;
}

function AdjustmentRow({ line, index: i, isLast, warehouseId, editable, errors, patch, move, remove }: RowProps) {
  const { t } = useTranslation('docs');
  const f = useCompanyFormat();
  const stock = useQuery({
    queryKey: ['stock', 'onhand', line.product_id, warehouseId],
    queryFn: () => stockApi.onHand(line.product_id, warehouseId),
    enabled: editable && !!warehouseId,
    staleTime: 15_000,
  });
  const onHand = editable ? (stock.data?.items[0]?.on_hand ?? (stock.isSuccess ? '0' : undefined)) : undefined;
  const hasDelta = line.delta !== '' && compareDecimal(line.delta, '0') !== 0;
  const after = onHand !== undefined && hasDelta ? new Big(onHand).plus(line.delta).toString() : undefined;
  const negative = hasDelta && compareDecimal(line.delta, '0') < 0;
  const needsCost = editable && hasDelta && !negative && onHand !== undefined && compareDecimal(onHand, '0') <= 0;
  const err = (k: string) => errors[`lines.${i}.${k}`];
  return (
    <Table.Tr>
      <Table.Td>{i + 1}</Table.Td>
      <Table.Td>{line.label}</Table.Td>
      <Table.Td ta="right">{onHand !== undefined ? <Qty fixed value={onHand} /> : stock.isLoading ? '…' : ''}</Table.Td>
      <Table.Td>
        {editable ? (
          <>
            <DecimalInput
              size="xs"
              aria-label={t('adjustments.deltaOf', { name: line.label })}
              value={line.delta}
              allowNegative
              decimals={4}
              minDecimals={2}
              onValueChange={(v) => patch(line.key, { delta: v })}
              error={err('quantity_delta') ?? (line.delta !== '' && !hasDelta ? t('adjustments.deltaZero') : undefined)}
              onKeyDown={(e) => {
                if ((e.key === '+' || e.key === '-') && line.delta !== '') {
                  e.preventDefault();
                  const abs = new Big(line.delta).abs().toString();
                  patch(line.key, { delta: e.key === '-' ? `-${abs}` : abs });
                }
              }}
            />
            {hasDelta && <Text size="xs" c={negative ? 'var(--erp-danger-fg)' : 'var(--erp-success-fg)'}>{negative ? `− ${t('adjustments.exit')}` : `+ ${t('adjustments.entry')}`}</Text>}
          </>
        ) : <Text className="erp-num" ta="right">{f.money(line.delta, 2)}</Text>}
      </Table.Td>
      <Table.Td ta="right">{after !== undefined ? <Qty fixed value={after} /> : ''}</Table.Td>
      <Table.Td>
        {editable ? (needsCost ? <MoneyInput size="xs" aria-label={t('adjustments.unitCostOf', { name: line.label })} value={line.unit_cost} decimals={4} min="0" onValueChange={(v) => patch(line.key, { unit_cost: v })} error={err('unit_cost')} /> : <Text size="xs" c="dimmed">{t('adjustments.costAuto')}</Text>) : line.unit_cost ? <Text className="erp-num" ta="right">{f.money(line.unit_cost, 4)}</Text> : ''}
      </Table.Td>
      <Table.Td>{editable ? <TextInput size="xs" aria-label={t('adjustments.noteOf', { name: line.label })} value={line.note} onChange={(e) => patch(line.key, { note: e.currentTarget.value })} /> : line.note}</Table.Td>
      {editable && (
        <Table.Td>
          <Group gap={2} wrap="nowrap">
            <ActionIcon variant="subtle" aria-label={t('lines.moveUpN', { n: i + 1 })} disabled={i === 0} onClick={() => move(i, -1)}><IconArrowUp size={14} aria-hidden /></ActionIcon>
            <ActionIcon variant="subtle" aria-label={t('lines.moveDownN', { n: i + 1 })} disabled={isLast} onClick={() => move(i, 1)}><IconArrowDown size={14} aria-hidden /></ActionIcon>
            <ActionIcon variant="subtle" color="red" aria-label={t('lines.removeN', { n: i + 1 })} onClick={remove}><IconTrash size={14} aria-hidden /></ActionIcon>
          </Group>
        </Table.Td>
      )}
    </Table.Tr>
  );
}
