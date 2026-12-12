import { useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import {
  Badge, Button, Checkbox, CloseButton, Group, Loader, Menu, Pagination, Paper, Popover, Select, Stack,
  Table, Text, TextInput,
} from '@mantine/core';
import { useDebouncedCallback, useHotkeys } from '@mantine/hooks';
import {
  IconArrowDown, IconArrowUp, IconArrowsSort, IconColumns, IconDownload, IconFilter, IconSearch,
} from '@tabler/icons-react';
import { flexRender, getCoreRowModel, useReactTable, type ColumnDef, type VisibilityState } from '@tanstack/react-table';
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router';
import { useTranslation } from 'react-i18next';
import type { ListParams, Page } from '@/api/types';
import { exportHref } from '@/api/endpoints';
import { PAGE_SIZES, useListParams } from '@/shared/hooks/useListParams';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { EmptyState, ErrorState, TableSkeleton } from './states';

declare module '@tanstack/react-table' {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  interface ColumnMeta<TData, TValue> {
    align?: 'left' | 'right' | 'center';
    type?: 'money' | 'qty' | 'date' | 'status' | 'text';
    /** Campo de la API para `sort`. Sin él, la columna no se ordena. */
    sortKey?: string;
    defaultHidden?: boolean;
    minWidth?: number | string;
  }
}

export interface FilterDef {
  key: string;
  label: string;
  type: 'select' | 'text';
  options?: { value: string; label: string }[];
  /** Valor inicial cuando la URL no trae el parámetro (p. ej. activo = true). */
  default?: string;
}

export interface BulkAction<Row> {
  key: string;
  label: string;
  color?: string;
  onClick: (rows: Row[]) => void | Promise<void>;
  /** Oculta la acción si no se cumple. */
  visible?: boolean;
}

export type DataTableColumn<Row> = ColumnDef<Row, unknown>;

export interface DataTableProps<Row> {
  queryKey: string;
  columns: DataTableColumn<Row>[];
  fetcher: (params: ListParams, signal?: AbortSignal) => Promise<Page<Row>>;
  getRowId?: (row: Row) => string;
  filters?: FilterDef[];
  searchPlaceholder?: string;
  /** Sin búsqueda libre (`q`). */
  hideSearch?: boolean;
  rowHref?: (row: Row) => string;
  onRowOpen?: (row: Row) => void;
  /** Descripción accesible de la tabla. */
  caption: string;
  selectable?: boolean;
  bulkActions?: BulkAction<Row>[];
  /** Ruta del listado en la API; añade "Exportar CSV" (`<ruta>/export`) si hay permiso. */
  exportPath?: string;
  exportPermission?: string;
  emptyState?: { title: string; description?: string; action?: ReactNode };
  toolbarExtra?: ReactNode;
  /** Celda final de acciones por fila (menú ⋯). */
  rowActions?: (row: Row) => ReactNode;
}

export function DataTable<Row>({
  queryKey, columns, fetcher, getRowId, filters = [], searchPlaceholder, hideSearch, rowHref, onRowOpen, caption,
  selectable, bulkActions = [], exportPath, exportPermission, emptyState, toolbarExtra, rowActions,
}: DataTableProps<Row>) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { can, readOnly } = usePermissions();

  const filterKeys = useMemo(() => filters.map((f) => f.key), [filters]);
  const defaults = useMemo(
    () => Object.fromEntries(filters.filter((f) => f.default !== undefined).map((f) => [f.key, f.default as string])),
    [filters],
  );
  const lp = useListParams(filterKeys, defaults);
  const { params } = lp;

  const query = useQuery({
    queryKey: [queryKey, params],
    queryFn: ({ signal }) => fetcher(params, signal),
    placeholderData: keepPreviousData,
  });
  const rows = useMemo(() => query.data?.items ?? [], [query.data]);
  const total = query.data?.total ?? 0;

  const idOf = useMemo(() => getRowId ?? ((r: Row) => String((r as { id: string | number }).id)), [getRowId]);

  // Columnas visibles
  const [visibility, setVisibility] = useState<VisibilityState>(() =>
    Object.fromEntries(columns.filter((c) => c.meta?.defaultHidden).map((c) => [String(c.id), false])),
  );

  // Selección (persiste entre páginas)
  const [selected, setSelected] = useState<Map<string, Row>>(new Map());
  const toggleRow = (row: Row) =>
    setSelected((prev) => {
      const next = new Map(prev);
      const id = idOf(row);
      if (next.has(id)) next.delete(id);
      else next.set(id, row);
      return next;
    });
  const allPageSelected = rows.length > 0 && rows.every((r) => selected.has(idOf(r)));
  const somePageSelected = rows.some((r) => selected.has(idOf(r)));
  const togglePage = () =>
    setSelected((prev) => {
      const next = new Map(prev);
      if (allPageSelected) rows.forEach((r) => next.delete(idOf(r)));
      else rows.forEach((r) => next.set(idOf(r), r));
      return next;
    });

  // eslint-disable-next-line react-hooks/incompatible-library -- TanStack Table devuelve funciones no memoizables; aquí es deliberado.
  const table = useReactTable({
    data: rows,
    columns,
    state: { columnVisibility: visibility },
    onColumnVisibilityChange: setVisibility,
    getCoreRowModel: getCoreRowModel(),
    manualPagination: true,
    manualSorting: true,
    manualFiltering: true,
    getRowId: idOf,
  });

  // Búsqueda con debounce de 300 ms
  const [searchText, setSearchText] = useState(params.q ?? '');
  const applySearch = useDebouncedCallback((v: string) => lp.setSearch(v), 300);
  const searchRef = useRef<HTMLInputElement>(null);
  useHotkeys([['/', () => searchRef.current?.focus()]]);

  // Teclado en el cuerpo
  const [active, setActive] = useState(0);
  const activeIndex = Math.min(active, Math.max(rows.length - 1, 0));
  const rowRefs = useRef<(HTMLTableRowElement | null)[]>([]);
  const openRow = (row: Row) => {
    if (rowHref) void navigate(rowHref(row));
    else onRowOpen?.(row);
  };
  const onBodyKeyDown = (e: KeyboardEvent<HTMLTableSectionElement>) => {
    if ((e.target as HTMLElement).closest('input,button,a,[role="menuitem"]') && e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const moveTo = (i: number) => {
      const n = Math.max(0, Math.min(rows.length - 1, i));
      setActive(n);
      rowRefs.current[n]?.focus();
    };
    const row = rows[activeIndex];
    if (e.key === 'ArrowDown') { e.preventDefault(); moveTo(activeIndex + 1); if (e.shiftKey && selectable) { const n = rows[activeIndex + 1]; if (n) setSelected((p) => new Map(p).set(idOf(n), n)); } }
    else if (e.key === 'ArrowUp') { e.preventDefault(); moveTo(activeIndex - 1); if (e.shiftKey && selectable) { const n = rows[activeIndex - 1]; if (n) setSelected((p) => new Map(p).set(idOf(n), n)); } }
    else if (e.key === 'Enter' && row) { e.preventDefault(); openRow(row); }
    else if (e.key === ' ' && row && selectable) { e.preventDefault(); toggleRow(row); }
    else if (e.key === 'a' && (e.ctrlKey || e.metaKey) && selectable) { e.preventDefault(); setSelected((p) => { const n = new Map(p); rows.forEach((r) => n.set(idOf(r), r)); return n; }); }
    else if (e.key === 'Escape') setSelected(new Map());
    else if (e.altKey && e.key === 'ArrowRight') lp.setPage(Math.min(Math.ceil(total / params.page_size), params.page + 1));
    else if (e.altKey && e.key === 'ArrowLeft') lp.setPage(Math.max(1, params.page - 1));
  };

  const pages = Math.max(1, Math.ceil(total / params.page_size));
  const from = total === 0 ? 0 : (params.page - 1) * params.page_size + 1;
  const to = Math.min(total, params.page * params.page_size);

  const activeFilters = filters.filter((f) => params.filters[f.key] !== undefined);
  const hasQuery = Boolean(params.q) || activeFilters.length > 0;
  const showExport = Boolean(exportPath) && can(exportPermission);
  const selectedRows = [...selected.values()];
  const visibleActions = readOnly ? [] : bulkActions.filter((a) => a.visible !== false);

  const sortCycle = (key: string) => {
    if (params.sort === key) lp.setSort(`-${key}`);
    else if (params.sort === `-${key}`) lp.setSort(undefined);
    else lp.setSort(key);
  };
  const filterLabel = (f: FilterDef) => {
    const v = params.filters[f.key];
    const opt = f.options?.find((o) => o.value === v);
    return `${f.label}: ${opt?.label ?? v}`;
  };

  const colCount = table.getVisibleLeafColumns().length + (selectable ? 1 : 0) + (rowActions ? 1 : 0);

  return (
    <Stack gap="sm">
      {selected.size > 0 && visibleActions.length > 0 ? (
        <Group justify="space-between" role="toolbar" aria-label={t('table.bulkBar')} p="xs" style={{ background: 'var(--erp-bg-selected)', borderRadius: 'var(--erp-r-md)' }}>
          <Group gap="sm">
            <Text fw={500} role="status">{t('table.selected', { count: selected.size })}</Text>
            {visibleActions.map((a) => (
              <Button key={a.key} size="xs" color={a.color} variant="default" onClick={() => void a.onClick(selectedRows)}>
                {a.label}
              </Button>
            ))}
          </Group>
          <Button size="xs" variant="subtle" onClick={() => setSelected(new Map())}>{t('actions.cancel')}</Button>
        </Group>
      ) : (
        <Group justify="space-between" wrap="wrap" gap="sm" role="search" aria-label={t('table.toolbar')}>
          <Group gap="sm" wrap="wrap">
            {!hideSearch && (
              <TextInput
                ref={searchRef}
                aria-label={t('table.search')}
                placeholder={searchPlaceholder ?? t('table.searchPlaceholder')}
                leftSection={<IconSearch size={16} aria-hidden />}
                rightSection={searchText ? <CloseButton size="sm" aria-label={t('table.clearSearch')} onClick={() => { setSearchText(''); lp.setSearch(''); }} /> : <Badge variant="default" size="xs" aria-hidden>/</Badge>}
                aria-keyshortcuts="/"
                value={searchText}
                onChange={(e) => { setSearchText(e.currentTarget.value); applySearch(e.currentTarget.value); }}
                onKeyDown={(e) => { if (e.key === 'Enter') { applySearch.flush(); } }}
                w={{ base: '100%', sm: 320 }}
              />
            )}
            {filters.length > 0 && (
              <Popover position="bottom-start" shadow="md" trapFocus withinPortal>
                <Popover.Target>
                  <Button variant="default" leftSection={<IconFilter size={16} aria-hidden />}>
                    {t('table.filters')}{lp.activeFilterCount > 0 ? ` (${lp.activeFilterCount})` : ''}
                  </Button>
                </Popover.Target>
                <Popover.Dropdown>
                  <Stack gap="sm" w={260}>
                    {filters.map((f) =>
                      f.type === 'select' ? (
                        <Select
                          key={f.key}
                          label={f.label}
                          data={f.options ?? []}
                          value={params.filters[f.key] ?? null}
                          onChange={(v) => lp.setFilter(f.key, v ?? undefined)}
                          clearable
                          allowDeselect
                          placeholder={t('table.all')}
                        />
                      ) : (
                        <TextInput key={f.key} label={f.label} defaultValue={params.filters[f.key] ?? ''} onBlur={(e) => lp.setFilter(f.key, e.currentTarget.value || undefined)} />
                      ),
                    )}
                    <Button variant="subtle" size="xs" onClick={lp.clearFilters}>{t('table.clearAll')}</Button>
                  </Stack>
                </Popover.Dropdown>
              </Popover>
            )}
            {toolbarExtra}
          </Group>
          <Group gap="sm">
            {query.isFetching && !query.isLoading && <Loader size="xs" aria-label={t('states.loading')} />}
            <Menu closeOnItemClick={false}>
              <Menu.Target>
                <Button variant="default" leftSection={<IconColumns size={16} aria-hidden />}>{t('table.columns')}</Button>
              </Menu.Target>
              <Menu.Dropdown>
                {table.getAllLeafColumns().map((c) => (
                  <Menu.Item key={c.id} component="div" role="menuitemcheckbox" aria-checked={c.getIsVisible()}>
                    <Checkbox label={typeof c.columnDef.header === 'string' ? c.columnDef.header : c.id} checked={c.getIsVisible()} onChange={c.getToggleVisibilityHandler()} />
                  </Menu.Item>
                ))}
              </Menu.Dropdown>
            </Menu>
            {showExport && exportPath && (
              <Button component="a" href={exportHref(exportPath, params)} download variant="default" leftSection={<IconDownload size={16} aria-hidden />}>
                {t('table.exportCsv')}
              </Button>
            )}
          </Group>
        </Group>
      )}

      {activeFilters.length > 0 && (
        <Group gap="xs" aria-label={t('table.activeFilters')} role="group">
          {activeFilters.map((f) => (
            <Badge key={f.key} variant="default" size="lg" rightSection={<CloseButton size="xs" aria-label={t('table.removeFilter', { name: filterLabel(f) })} onClick={() => lp.setFilter(f.key, undefined)} />}>
              {filterLabel(f)}
            </Badge>
          ))}
          <Button variant="subtle" size="xs" onClick={lp.clearFilters}>{t('table.clearAll')}</Button>
        </Group>
      )}

      <Paper p={0} style={{ overflow: 'hidden' }}>
        {query.isLoading ? (
          <div style={{ padding: 'var(--erp-sp-4)' }}><TableSkeleton columns={Math.max(3, colCount)} /></div>
        ) : query.isError && !query.data ? (
          <div style={{ padding: 'var(--erp-sp-4)' }}><ErrorState error={query.error} onRetry={() => void query.refetch()} /></div>
        ) : rows.length === 0 ? (
          <EmptyState
            variant={hasQuery ? 'filtered' : 'empty'}
            title={hasQuery ? t('table.noResults') : (emptyState?.title ?? t('table.empty'))}
            description={hasQuery ? undefined : emptyState?.description}
            action={hasQuery ? <Button variant="default" onClick={lp.clearFilters}>{t('table.clearFilters')}</Button> : emptyState?.action}
          />
        ) : (
          <Table.ScrollContainer minWidth={640}>
            <Table aria-label={caption} aria-busy={query.isFetching} stickyHeader style={{ opacity: query.isFetching && !query.isLoading ? 0.6 : 1 }}>
              <Table.Thead>
                {table.getHeaderGroups().map((hg) => (
                  <Table.Tr key={hg.id}>
                    {selectable && (
                      <Table.Th scope="col" w={40}>
                        <Checkbox aria-label={t('table.selectPage')} checked={allPageSelected} indeterminate={!allPageSelected && somePageSelected} onChange={togglePage} />
                      </Table.Th>
                    )}
                    {hg.headers.map((h) => {
                      const meta = h.column.columnDef.meta;
                      const key = meta?.sortKey;
                      const dir = key && params.sort === key ? 'ascending' : key && params.sort === `-${key}` ? 'descending' : 'none';
                      const label = flexRender(h.column.columnDef.header, h.getContext());
                      return (
                        <Table.Th
                          key={h.id}
                          scope="col"
                          aria-sort={key ? dir : undefined}
                          style={{ textAlign: meta?.align ?? 'left', minWidth: meta?.minWidth, whiteSpace: 'nowrap', background: 'var(--erp-bg-subtle)' }}
                        >
                          {key ? (
                            <Button
                              variant="subtle"
                              color="gray"
                              size="compact-sm"
                              onClick={() => sortCycle(key)}
                              rightSection={dir === 'ascending' ? <IconArrowUp size={14} aria-hidden /> : dir === 'descending' ? <IconArrowDown size={14} aria-hidden /> : <IconArrowsSort size={14} aria-hidden />}
                              aria-label={t('table.sortBy', { name: typeof h.column.columnDef.header === 'string' ? h.column.columnDef.header : h.id })}
                              style={{ fontWeight: 600 }}
                            >
                              {label}
                            </Button>
                          ) : (
                            label
                          )}
                        </Table.Th>
                      );
                    })}
                    {rowActions && <Table.Th scope="col" w={48}><span className="visually-hidden">{t('table.actions')}</span></Table.Th>}
                  </Table.Tr>
                ))}
              </Table.Thead>
              <Table.Tbody onKeyDown={onBodyKeyDown}>
                {table.getRowModel().rows.map((r, i) => {
                  const isSel = selected.has(r.id);
                  return (
                    <Table.Tr
                      key={r.id}
                      ref={(el) => { rowRefs.current[i] = el; }}
                      tabIndex={i === activeIndex ? 0 : -1}
                      aria-selected={selectable ? isSel : undefined}
                      onFocus={() => setActive(i)}
                      onClick={(e) => { if (!(e.target as HTMLElement).closest('input,button,a,label')) openRow(r.original); }}
                      style={{ minHeight: 'var(--erp-row-h)', cursor: rowHref || onRowOpen ? 'pointer' : undefined, background: isSel ? 'var(--erp-bg-selected)' : undefined }}
                    >
                      {selectable && (
                        <Table.Td>
                          <Checkbox aria-label={t('table.selectRow')} checked={isSel} onChange={() => toggleRow(r.original)} />
                        </Table.Td>
                      )}
                      {r.getVisibleCells().map((c) => {
                        const meta = c.column.columnDef.meta;
                        const num = meta?.type === 'money' || meta?.type === 'qty';
                        return (
                          <Table.Td key={c.id} className={num ? 'num' : undefined} style={{ textAlign: meta?.align ?? (num ? 'right' : 'left'), padding: '0 var(--erp-cell-px)', height: 'var(--erp-row-h)', maxWidth: 360, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                            {flexRender(c.column.columnDef.cell, c.getContext())}
                          </Table.Td>
                        );
                      })}
                      {rowActions && <Table.Td>{rowActions(r.original)}</Table.Td>}
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
      </Paper>

      {rows.length > 0 && (
        <Group justify="space-between" wrap="wrap" gap="sm">
          <Text size="sm" c="dimmed" aria-live="polite" role="status">
            {t('table.showing', { from, to, total })}
          </Text>
          <Group gap="sm">
            <Select
              aria-label={t('table.pageSize')}
              w={90}
              data={PAGE_SIZES.map((n) => ({ value: String(n), label: String(n) }))}
              value={String(params.page_size)}
              onChange={(v) => v && lp.setPageSize(Number(v))}
              allowDeselect={false}
            />
            <Pagination total={pages} value={params.page} onChange={lp.setPage} getControlProps={(c) => ({ 'aria-label': t(`table.page.${c}`) })} />
          </Group>
        </Group>
      )}
    </Stack>
  );
}
