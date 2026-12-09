import { useState, type ReactNode } from 'react';
import { ActionIcon, Button, Drawer, Group, Menu } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconDots, IconPlus } from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import type { DefaultValues, FieldValues, UseFormReturn } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import type { z } from 'zod';
import type { ListParams } from '@/api/types';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { localPage, type LocalListConfig } from '@/shared/lib/localList';
import { DataTable, type DataTableColumn, type FilterDef } from './DataTable';
import { MasterForm } from './MasterForm';
import { PageHeader, type Crumb } from './PageHeader';

export interface MenuEntry {
  key: string;
  label: string;
  color?: string;
  onClick: () => void | Promise<void>;
  hidden?: boolean;
}

export interface CrudContext<Row, Values extends FieldValues> {
  openCreate: (preset?: Partial<Values>) => void;
  openEdit: (row: Row) => void;
  reload: () => Promise<void>;
}

export interface MasterCrudPageProps<Row extends { id: string }, Values extends FieldValues> {
  title: string;
  description?: string;
  breadcrumbs: Crumb[];
  /** Dentro de otra pantalla (pestañas): sin cabecera de página. */
  embedded?: boolean;
  /** Clave de caché del listado (y prefijo invalidado tras guardar). */
  queryKey: string;
  load: () => Promise<Row[]>;
  columns: DataTableColumn<Row>[];
  local?: LocalListConfig<Row>;
  filters?: FilterDef[];
  caption: string;
  createPermission: string;
  editPermission: string;
  newLabel: string;
  drawerTitle: (row: Row | null) => string;
  schema: z.ZodType;
  initialValues: (row: Row | null, preset?: Partial<Values>) => DefaultValues<Values>;
  save: (values: Values, row: Row | null) => Promise<unknown>;
  fields: (row: Row | null, form: UseFormReturn<Values>) => ReactNode;
  rowMenu?: (row: Row, ctx: CrudContext<Row, Values>) => MenuEntry[];
  emptyState?: { title: string; description?: string };
  fieldLabels?: Record<string, string>;
  drawerSize?: string | number;
  headerExtra?: ReactNode;
  /** Prefijos de caché adicionales a invalidar (p. ej. 'lookups'). */
  alsoInvalidate?: string[];
}

/** Listado + cajón con MasterForm para maestros simples (alta y edición en la misma pantalla). */
export function MasterCrudPage<Row extends { id: string }, Values extends FieldValues>(p: MasterCrudPageProps<Row, Values>) {
  const { t } = useTranslation();
  const { can } = usePermissions();
  const qc = useQueryClient();
  const [drawer, setDrawer] = useState<{ row: Row | null; preset?: Partial<Values> } | null>(null);
  const canEdit = can(p.editPermission);

  const reload = async () => {
    await qc.invalidateQueries({ queryKey: [p.queryKey] });
    for (const k of p.alsoInvalidate ?? []) await qc.invalidateQueries({ queryKey: [k] });
  };
  const ctx: CrudContext<Row, Values> = {
    openCreate: (preset) => setDrawer({ row: null, preset }),
    openEdit: (row) => setDrawer({ row }),
    reload,
  };

  const fetcher = async (params: ListParams) => localPage(await p.load(), params, p.local);
  const menuFor = (row: Row) => {
    const entries: MenuEntry[] = [
      ...(canEdit ? [{ key: 'edit', label: t('actions.edit'), onClick: () => setDrawer({ row }) }] : []),
      ...(p.rowMenu?.(row, ctx) ?? []),
    ].filter((e) => !e.hidden);
    return entries;
  };

  return (
    <>
      {(() => {
        const actions = (
          <>
            {p.headerExtra}
            {can(p.createPermission) && (
              <Button leftSection={<IconPlus size={16} aria-hidden />} onClick={() => setDrawer({ row: null })}>{p.newLabel}</Button>
            )}
          </>
        );
        return p.embedded ? (
          <Group justify="flex-end" mb="sm">{actions}</Group>
        ) : (
          <PageHeader title={p.title} description={p.description} breadcrumbs={p.breadcrumbs} actions={actions} />
        );
      })()}
      <DataTable<Row>
        queryKey={p.queryKey}
        caption={p.caption}
        columns={p.columns}
        fetcher={fetcher}
        filters={p.filters}
        onRowOpen={(row) => setDrawer({ row })}
        emptyState={{ ...p.emptyState, title: p.emptyState?.title ?? t('table.empty') }}
        rowActions={(row) => {
          const entries = menuFor(row);
          if (entries.length === 0) return null;
          return (
            <Menu position="bottom-end">
              <Menu.Target>
                <ActionIcon aria-label={t('table.rowMenu')}><IconDots size={18} /></ActionIcon>
              </Menu.Target>
              <Menu.Dropdown>
                {entries.map((e) => (
                  <Menu.Item key={e.key} color={e.color} onClick={() => void e.onClick()}>{e.label}</Menu.Item>
                ))}
              </Menu.Dropdown>
            </Menu>
          );
        }}
      />
      <Drawer opened={drawer !== null} onClose={() => setDrawer(null)} position="right" size={p.drawerSize ?? 480} title={drawer ? p.drawerTitle(drawer.row) : ''} trapFocus>
        {drawer && (
          <MasterForm<Values>
            key={drawer.row?.id ?? 'new'}
            layout="inline"
            schema={p.schema}
            defaultValues={p.initialValues(drawer.row, drawer.preset)}
            readOnly={drawer.row ? !canEdit : false}
            fieldLabels={p.fieldLabels}
            onCancel={() => setDrawer(null)}
            onReload={() => { setDrawer(null); void reload(); }}
            onSubmit={async (values) => {
              await p.save(values, drawer.row);
              await reload();
              notifications.show({ color: 'green', message: t('actions.saved') });
              setDrawer(null);
            }}
          >
            {(form) => <div style={{ display: 'grid', gap: 'var(--erp-sp-3)' }}>{p.fields(drawer.row, form)}</div>}
          </MasterForm>
        )}
      </Drawer>
    </>
  );
}
