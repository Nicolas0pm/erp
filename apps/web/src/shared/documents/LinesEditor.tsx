import { memo, useCallback, useEffect, useMemo, useRef, type KeyboardEvent } from 'react';
import { ActionIcon, Anchor, Button, Checkbox, Group, Popover, Select, Table, Text, TextInput, Tooltip } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconAlertTriangle, IconArrowDown, IconArrowUp, IconCopy, IconTrash } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { DecimalInput, PercentInput } from '@/shared/components/DecimalInputs';
import { lineAmount, type TaxRef } from './calc';
import { emptyLine, newLineKey, type EditorLine, type LineProductService, type ProductHit, type UomOpt } from './lineTypes';
import { ProductCombobox } from './ProductCombobox';

// Índices de columna navegables (data-cell="fila-columna").
const C = { product: 0, description: 1, qty: 2, uom: 3, price: 4, discount: 5, taxes: 6 } as const;
const LAST_COL = C.taxes;
const MAX_UNDO = 20;
const FIELD_COL: Record<string, number> = {
  product_id: C.product, description: C.description, quantity: C.qty, uom_id: C.uom, unit_price: C.price, discount_percent: C.discount, tax_ids: C.taxes,
};

export interface TrackingColumn {
  key: string;
  label: string;
}

export interface LinesEditorProps {
  lines: EditorLine[];
  onChange: (lines: EditorLine[]) => void;
  productService: LineProductService;
  taxOptions: TaxRef[];
  uomOptions: UomOpt[];
  pricesIncludeTax: boolean;
  currency: string;
  /** Decimales de la moneda para el importe de línea (por defecto 2). */
  decimals?: number;
  readOnly?: boolean;
  /** Etiqueta de la columna de precio ("Coste unit." en compras). */
  priceLabel?: string;
  /** Columnas de seguimiento de solo lectura (recibido, facturado...), valores en `line.tracking[key]`. */
  trackingColumns?: TrackingColumn[];
  /** Errores del servidor por celda: clave `lines.<i>.<campo>` (ver `apiFieldToPath`). */
  errors?: Record<string, string>;
  caption: string;
  /** Segundo Esc: salir de la rejilla hacia el formulario. */
  onExit?: () => void;
  /**
   * Modo restringido (rectificativa en borrador): solo se editan los campos indicados de las líneas existentes;
   * no se puede añadir, duplicar, mover ni eliminar líneas ni cambiar producto, descripción, unidad, descuento o impuestos.
   */
  restricted?: { fields: ('quantity' | 'unit_price')[] };
}

interface RowProps {
  line: EditorLine;
  index: number;
  isLast: boolean;
  service: LineProductService;
  taxOptions: TaxRef[];
  uomOptions: UomOpt[];
  decimals: number;
  restricted?: { fields: ('quantity' | 'unit_price')[] };
  errors: Record<string, string>;
  patch: (i: number, p: Partial<EditorLine>) => void;
  pick: (i: number, hit: ProductHit) => void;
  duplicate: (i: number) => void;
  remove: (i: number) => void;
  move: (i: number, dir: -1 | 1) => void;
}

const LineRow = memo(function LineRow({ line, index: i, isLast, service, taxOptions, uomOptions, decimals, restricted, errors, patch, pick, duplicate, remove, move }: RowProps) {
  const { t } = useTranslation('docs');
  const err = (f: string) => errors[`lines.${i}.${f}`];
  const hasErr = Object.keys(errors).some((k) => k.startsWith(`lines.${i}.`));
  const uoms = uomOptions.filter((u) => !line.uom_category_id || u.category_id === line.uom_category_id);
  const cell = (c: number) => ({ 'data-cell': `${i}-${c}`, role: 'gridcell' as const });
  const selectedTaxIds = line.taxes.map((x) => x.id);
  return (
    <Table.Tr role="row" aria-rowindex={i + 2}>
      <Table.Td role="gridcell" w={44}>
        <Group gap={2} wrap="nowrap">
          <Text size="xs" c="dimmed">{i + 1}</Text>
          {hasErr && <IconAlertTriangle size={14} color="var(--erp-danger-fg)" aria-label={t('lines.rowHasErrors', { n: i + 1 })} role="img" />}
        </Group>
      </Table.Td>
      <Table.Td {...cell(C.product)} miw={200}>
        <ProductCombobox service={service} value={line.product_label} onPick={(h) => pick(i, h)} invalid={!!err('product_id')} ariaLabel={t('lines.productN', { n: i + 1 })} placeholder={t('lines.freeLine')} disabled={!!restricted} />
      </Table.Td>
      <Table.Td {...cell(C.description)} miw={180}>
        <TextInput size="xs" readOnly={!!restricted} aria-label={t('lines.descriptionN', { n: i + 1 })} value={line.description} error={!!err('description')} aria-invalid={!!err('description') || undefined} onChange={(e) => patch(i, { description: e.currentTarget.value })} />
      </Table.Td>
      <Table.Td {...cell(C.qty)} w={110}>
        <DecimalInput size="xs" aria-label={t('lines.quantityN', { n: i + 1 })} value={line.quantity} onValueChange={(v) => patch(i, { quantity: v })} decimals={4} minDecimals={2} min="0" minExclusive readOnly={!!restricted && !restricted.fields.includes('quantity')} error={err('quantity') ? true : undefined} />
      </Table.Td>
      <Table.Td {...cell(C.uom)} w={100}>
        <Select size="xs" aria-label={t('lines.uomN', { n: i + 1 })} data={uoms.map((u) => ({ value: u.id, label: u.code }))} value={line.uom_id || null} onChange={(v) => patch(i, { uom_id: v ?? '' })} allowDeselect={false} readOnly={!!restricted} error={!!err('uom_id')} comboboxProps={{ withinPortal: true }} />
      </Table.Td>
      <Table.Td {...cell(C.price)} w={120}>
        <DecimalInput size="xs" aria-label={t('lines.priceN', { n: i + 1 })} value={line.unit_price} onValueChange={(v) => patch(i, { unit_price: v })} decimals={6} minDecimals={2} min="0" readOnly={!!restricted && !restricted.fields.includes('unit_price')} error={err('unit_price') ? true : undefined} />
      </Table.Td>
      <Table.Td {...cell(C.discount)} w={90}>
        <PercentInput size="xs" aria-label={t('lines.discountN', { n: i + 1 })} value={line.discount_percent} onValueChange={(v) => patch(i, { discount_percent: v })} readOnly={!!restricted} error={err('discount_percent') ? true : undefined} />
      </Table.Td>
      <Table.Td {...cell(C.taxes)} w={150}>
        <Popover position="bottom-start" withinPortal shadow="md" trapFocus>
          <Popover.Target>
            <Button size="compact-xs" variant="default" fullWidth disabled={!!restricted} aria-label={t('lines.taxesN', { n: i + 1 })} styles={{ label: { overflow: 'hidden', textOverflow: 'ellipsis' } }}>
              {line.taxes.length > 0 ? line.taxes.map((x) => x.name).join(', ') : t('lines.noTaxes')}
            </Button>
          </Popover.Target>
          <Popover.Dropdown>
            <Checkbox.Group
              label={t('lines.taxesN', { n: i + 1 })}
              value={selectedTaxIds}
              onChange={(ids) => patch(i, { taxes: taxOptions.filter((x) => ids.includes(x.id)).concat(line.taxes.filter((x) => ids.includes(x.id) && !taxOptions.some((o) => o.id === x.id))) })}
            >
              <Group gap={6} mt={4} style={{ flexDirection: 'column', alignItems: 'flex-start' }}>
                {taxOptions.map((x) => <Checkbox key={x.id} value={x.id} label={x.name} />)}
              </Group>
            </Checkbox.Group>
          </Popover.Dropdown>
        </Popover>
      </Table.Td>
      <Table.Td role="gridcell" ta="right" className="erp-num" miw={100}>{formatAmt(lineAmount(line, decimals))}</Table.Td>
      <Table.Td role="gridcell" w={120}>
        {!restricted && <Group gap={2} wrap="nowrap">
          <Tooltip label={t('lines.moveUp')}><ActionIcon variant="subtle" size="md" aria-label={t('lines.moveUpN', { n: i + 1 })} disabled={i === 0} onClick={() => move(i, -1)}><IconArrowUp size={14} aria-hidden /></ActionIcon></Tooltip>
          <Tooltip label={t('lines.moveDown')}><ActionIcon variant="subtle" size="md" aria-label={t('lines.moveDownN', { n: i + 1 })} disabled={isLast} onClick={() => move(i, 1)}><IconArrowDown size={14} aria-hidden /></ActionIcon></Tooltip>
          <Tooltip label={t('lines.duplicate')}><ActionIcon variant="subtle" size="md" aria-label={t('lines.duplicateN', { n: i + 1 })} onClick={() => duplicate(i)}><IconCopy size={14} aria-hidden /></ActionIcon></Tooltip>
          <Tooltip label={t('lines.remove')}><ActionIcon variant="subtle" color="red" size="md" aria-label={t('lines.removeN', { n: i + 1 })} onClick={() => remove(i)}><IconTrash size={14} aria-hidden /></ActionIcon></Tooltip>
        </Group>}
      </Table.Td>
    </Table.Tr>
  );
});

function formatAmt(v: string): string {
  // El separador de miles/decimal lo pone la vista previa de totales; aquí, cadena legible estable.
  const [i = '0', d = ''] = v.split('.');
  return `${i.replace(/\B(?=(\d{3})+(?!\d))/g, '.')}${d ? `,${d}` : ''}`;
}

/** Aplica los valores por defecto del producto sobre la línea (descripción, unidad, precio, impuestos). */
async function lineFromHit(service: LineProductService, hit: ProductHit, base?: EditorLine): Promise<EditorLine> {
  const d = await service.defaults(hit);
  return { ...(base ?? emptyLine({ quantity: '1' })), product_id: hit.id, ...d };
}

/**
 * Editor de líneas de documento (rejilla con teclado, docs/07 §5.5). Genérico: el origen de productos
 * (precio de compra o de venta) y las columnas de seguimiento vienen por props.
 * Atajos: Tab/Mayús+Tab, Enter (baja), ↑/↓, Ctrl+Enter (línea nueva), Ctrl+D, Ctrl+Supr, Alt+↑/↓, Ctrl+Z, Esc.
 */
export function LinesEditor({
  lines, onChange, productService, taxOptions, uomOptions, pricesIncludeTax, currency, decimals = 2, readOnly = false,
  priceLabel, trackingColumns = [], errors = {}, caption, onExit, restricted,
}: LinesEditorProps) {
  const { t } = useTranslation('docs');
  const gridRef = useRef<HTMLDivElement>(null);
  const linesRef = useRef(lines);
  useEffect(() => {
    linesRef.current = lines;
  });
  const history = useRef<EditorLine[][]>([]);
  const pendingFocus = useRef<{ r: number; c: number } | null>(null);

  const commit = useCallback(
    (next: EditorLine[], record = true) => {
      if (record) history.current = [...history.current.slice(-(MAX_UNDO - 1)), linesRef.current];
      onChange(next);
    },
    [onChange],
  );

  const focusCell = useCallback((r: number, c: number) => {
    const root = gridRef.current;
    if (!root) return false;
    const el = root.querySelector<HTMLElement>(`[data-cell="${r}-${c}"] input, [data-cell="${r}-${c}"] button, [data-cell="${r}-${c}"] select`);
    if (!el) return false;
    el.focus();
    if (el instanceof HTMLInputElement) el.select();
    return true;
  }, []);

  useEffect(() => {
    const p = pendingFocus.current;
    if (p && focusCell(p.r, p.c)) pendingFocus.current = null;
  });

  const patch = useCallback(
    (i: number, p: Partial<EditorLine>) => {
      commit(linesRef.current.map((l, idx) => (idx === i ? { ...l, ...p } : l)), false);
    },
    [commit],
  );
  const pick = useCallback(
    (i: number, hit: ProductHit) => {
      void lineFromHit(productService, hit, linesRef.current[i]).then((nl) => {
        commit(linesRef.current.map((l, idx) => (idx === i ? nl : l)));
        pendingFocus.current = { r: i, c: C.qty };
      });
    },
    [commit, productService],
  );
  const addFromHit = useCallback(
    (hit: ProductHit) => {
      void lineFromHit(productService, hit).then((nl) => {
        const idx = linesRef.current.length;
        commit([...linesRef.current, nl]);
        pendingFocus.current = { r: idx, c: C.qty };
      });
    },
    [commit, productService],
  );
  const addBlank = useCallback(
    (after: number) => {
      const next = [...linesRef.current];
      next.splice(after + 1, 0, emptyLine());
      commit(next);
      pendingFocus.current = { r: after + 1, c: C.product };
    },
    [commit],
  );
  const duplicate = useCallback(
    (i: number) => {
      const src = linesRef.current[i];
      if (!src) return;
      const next = [...linesRef.current];
      next.splice(i + 1, 0, { ...src, key: newLineKey(), id: undefined, tracking: undefined });
      commit(next);
      pendingFocus.current = { r: i + 1, c: C.qty };
    },
    [commit],
  );
  const undo = useCallback(() => {
    const prev = history.current.pop();
    if (prev) onChange(prev);
  }, [onChange]);
  const remove = useCallback(
    (i: number) => {
      const before = linesRef.current;
      commit(before.filter((_, idx) => idx !== i));
      notifications.show({
        color: 'gray',
        autoClose: 8000,
        message: (
          <Group gap="sm">
            <Text size="sm">{t('lines.removed', { n: i + 1 })}</Text>
            <Button size="compact-xs" variant="default" onClick={() => { onChange(before); notifications.clean(); }}>{t('lines.undo')}</Button>
          </Group>
        ),
      });
      pendingFocus.current = { r: Math.max(0, Math.min(i, before.length - 2)), c: C.product };
    },
    [commit, onChange, t],
  );
  const move = useCallback(
    (i: number, dir: -1 | 1) => {
      const j = i + dir;
      const cur = linesRef.current;
      if (j < 0 || j >= cur.length) return;
      const next = [...cur];
      const a = next[i];
      const b = next[j];
      if (!a || !b) return;
      next[i] = b;
      next[j] = a;
      commit(next);
    },
    [commit],
  );

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (readOnly) return;
    const target = e.target as HTMLElement;
    const cellEl = target.closest<HTMLElement>('[data-cell]');
    const mod = e.ctrlKey || e.metaKey;
    if (e.key === 'Escape') {
      if (target === gridRef.current) onExit?.();
      else gridRef.current?.focus();
      e.preventDefault();
      return;
    }
    if (!cellEl) return;
    const [rs, cs] = (cellEl.dataset.cell ?? '0-0').split('-');
    const r = Number(rs);
    const c = Number(cs);
    const n = linesRef.current.length;
    const key = e.key.toLowerCase();
    if (restricted) {
      // Solo navegación entre celdas editables: Enter baja y flechas cambian de fila.
      if (!mod && !e.altKey && e.key === 'Enter' && !(target instanceof HTMLButtonElement)) {
        e.preventDefault();
        focusCell(r + 1, c);
      } else if (!mod && !e.altKey && (e.key === 'ArrowDown' || e.key === 'ArrowUp') && target instanceof HTMLInputElement) {
        e.preventDefault();
        focusCell(e.key === 'ArrowDown' ? r + 1 : r - 1, c);
      }
      return;
    }
    if (mod && e.key === 'Enter') {
      e.preventDefault();
      addBlank(r);
    } else if (mod && key === 'd') {
      e.preventDefault();
      duplicate(r);
    } else if (mod && (e.key === 'Delete' || e.key === 'Backspace')) {
      e.preventDefault();
      remove(r);
    } else if (mod && key === 'z') {
      e.preventDefault();
      undo();
    } else if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
      e.preventDefault();
      const dir = e.key === 'ArrowUp' ? -1 : 1;
      move(r, dir);
      pendingFocus.current = { r: r + dir, c };
    } else if (!mod && e.key === 'Enter' && !(target instanceof HTMLButtonElement)) {
      e.preventDefault();
      if (r + 1 < n) focusCell(r + 1, c);
      else gridRef.current?.querySelector<HTMLInputElement>('[data-add-row] input')?.focus();
    } else if (!mod && (e.key === 'ArrowDown' || e.key === 'ArrowUp') && target instanceof HTMLInputElement && target.getAttribute('role') !== 'combobox') {
      e.preventDefault();
      focusCell(e.key === 'ArrowDown' ? r + 1 : r - 1, c);
    } else if (e.key === 'Tab' && !e.shiftKey && r === n - 1 && c === LAST_COL) {
      e.preventDefault();
      addBlank(r);
    }
  };

  const totalColSpan = (readOnly ? 9 : 10) + (readOnly ? trackingColumns.length : 0);
  const lineErrors = useMemo(
    () => Object.entries(errors).filter(([k]) => k.startsWith('lines.')).map(([k, m]) => ({ k, m, row: Number(k.split('.')[1]) })),
    [errors],
  );

  const fmt = (v: string | undefined) => formatAmt(v ?? '0');

  return (
    <div>
      {/* Contenedor de la rejilla: delega el teclado (patrón ARIA grid) y recibe el foco con el primer Esc. */}
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions */}
      <div
        ref={gridRef}
        tabIndex={-1}
        role="group"
        aria-label={caption}
        onKeyDown={onKeyDown}
        style={{ overflowX: 'auto', outline: 'none' }}
        data-testid="lines-editor"
      >
        <Table role="grid" aria-label={caption} aria-rowcount={lines.length + 2} verticalSpacing={4} horizontalSpacing="xs" withRowBorders stickyHeader>
          <Table.Thead>
            <Table.Tr role="row">
              <Table.Th role="columnheader" scope="col">#</Table.Th>
              <Table.Th role="columnheader" scope="col">{t('lines.product')}</Table.Th>
              <Table.Th role="columnheader" scope="col">{t('lines.description')}</Table.Th>
              <Table.Th role="columnheader" scope="col" ta="right">{t('lines.quantity')}</Table.Th>
              <Table.Th role="columnheader" scope="col">{t('lines.uom')}</Table.Th>
              <Table.Th role="columnheader" scope="col" ta="right">{priceLabel ?? t('lines.price')} ({pricesIncludeTax ? t('lines.taxIncl') : t('lines.taxExcl')})</Table.Th>
              <Table.Th role="columnheader" scope="col" ta="right">{t('lines.discount')}</Table.Th>
              <Table.Th role="columnheader" scope="col">{t('lines.taxes')}</Table.Th>
              <Table.Th role="columnheader" scope="col" ta="right">{t('lines.amount')} ({currency})</Table.Th>
              {readOnly && trackingColumns.map((tc) => <Table.Th key={tc.key} role="columnheader" scope="col" ta="right">{tc.label}</Table.Th>)}
              {!readOnly && <Table.Th role="columnheader" scope="col"><span className="visually-hidden">{t('lines.actions')}</span></Table.Th>}
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {lines.length === 0 && readOnly && (
              <Table.Tr role="row"><Table.Td colSpan={totalColSpan} role="gridcell"><Text c="dimmed" size="sm">{t('lines.empty')}</Text></Table.Td></Table.Tr>
            )}
            {!readOnly && lines.map((l, i) => (
              <LineRow
                key={l.key} line={l} index={i} isLast={i === lines.length - 1} service={productService} taxOptions={taxOptions} uomOptions={uomOptions}
                decimals={decimals} restricted={restricted} errors={errors} patch={patch} pick={pick} duplicate={duplicate} remove={remove} move={move}
              />
            ))}
            {readOnly && lines.map((l, i) => (
              <Table.Tr key={l.key} role="row">
                <Table.Td role="gridcell">{i + 1}</Table.Td>
                <Table.Td role="gridcell">{l.product_label}</Table.Td>
                <Table.Td role="gridcell">{l.description}</Table.Td>
                <Table.Td role="gridcell" ta="right" className="erp-num">{fmt(l.quantity)}</Table.Td>
                <Table.Td role="gridcell">{uomOptions.find((u) => u.id === l.uom_id)?.code ?? ''}</Table.Td>
                <Table.Td role="gridcell" ta="right" className="erp-num">{fmt(l.unit_price)}</Table.Td>
                <Table.Td role="gridcell" ta="right" className="erp-num">{fmt(l.discount_percent)} %</Table.Td>
                <Table.Td role="gridcell">{l.taxes.map((x) => x.name).join(', ')}</Table.Td>
                <Table.Td role="gridcell" ta="right" className="erp-num">{fmt(lineAmount(l, decimals))}</Table.Td>
                {trackingColumns.map((tc) => <Table.Td key={tc.key} role="gridcell" ta="right" className="erp-num">{fmt(l.tracking?.[tc.key])}</Table.Td>)}
              </Table.Tr>
            ))}
            {!readOnly && !restricted && (
              <Table.Tr role="row" data-add-row>
                <Table.Td role="gridcell" c="dimmed">{lines.length + 1}</Table.Td>
                <Table.Td role="gridcell" colSpan={totalColSpan - 1}>
                  <ProductCombobox service={productService} onPick={addFromHit} ariaLabel={t('lines.addProduct')} placeholder={t('lines.addHint')} />
                </Table.Td>
              </Table.Tr>
            )}
          </Table.Tbody>
        </Table>
      </div>
      {lineErrors.length > 0 && (
        <div role="alert" data-testid="lines-errors" style={{ marginTop: 8 }}>
          {lineErrors.map((x) => (
            <Text key={x.k} size="sm" c="var(--erp-danger-fg)">
              <Anchor component="button" type="button" size="sm" onClick={() => focusCell(x.row, FIELD_COL[x.k.split('.')[2] ?? ''] ?? C.qty)}>
                {t('lines.errorLine', { n: x.row + 1 })}
              </Anchor>
              : {x.m}
            </Text>
          ))}
        </div>
      )}
    </div>
  );
}
