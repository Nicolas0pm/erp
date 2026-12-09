import { useMemo, useState } from 'react';
import { Checkbox, Group, SegmentedControl, Stack, Table, Text, TextInput, Button } from '@mantine/core';
import { IconChevronDown, IconChevronRight, IconSearch } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import type { PermissionOut } from '@/api/types';
import { PERMISSION_ACTIONS } from '@/shared/lib/permissions';
import {
  buildMatrix, groupState, resourceCodes, setGroup, togglePermission, type MatrixResource,
} from './permissionMatrix';

const humanize = (s: string) => s.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase());

export interface PermissionMatrixProps {
  catalog: readonly PermissionOut[];
  value: readonly string[];
  onChange: (codes: string[]) => void;
  readOnly?: boolean;
}

/** Matriz módulo/recurso x acción con casillas de fila, columna y módulo (estado intermedio = mixed). */
export function PermissionMatrix({ catalog, value, onChange, readOnly }: PermissionMatrixProps) {
  const { t } = useTranslation('settings');
  const matrix = useMemo(() => buildMatrix(catalog), [catalog]);
  const allResources = useMemo(() => matrix.flatMap((m) => m.resources), [matrix]);
  const [filter, setFilter] = useState('');
  const [mode, setMode] = useState<'all' | 'granted'>('all');
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const granted = useMemo(() => new Set(value), [value]);

  const modLabel = (m: string) => t(`permissions.modules.${m}`, { defaultValue: humanize(m) });
  const resLabel = (r: MatrixResource) => t(`permissions.resources.${r.module}.${r.resource}`, { defaultValue: humanize(r.resource) });
  const actLabel = (a: string) => t(`permissions.actions.${a}`, { defaultValue: humanize(a) });

  const needle = filter.trim().toLowerCase();
  const visibleModules = matrix
    .map((m) => ({
      ...m,
      resources: m.resources.filter((r) => {
        if (needle && !`${modLabel(m.module)} ${resLabel(r)}`.toLowerCase().includes(needle)) return false;
        if (mode === 'granted' && !resourceCodes(r).some((c) => granted.has(c))) return false;
        return true;
      }),
    }))
    .filter((m) => m.resources.length > 0);

  const columnPerms = (action: string) => allResources.flatMap((r) => (r.actions[action] ? [r.actions[action]] : []));
  const toggle = (res: MatrixResource, perm: PermissionOut, on: boolean) => onChange(togglePermission(value, res, perm, on));
  const group = (perms: PermissionOut[], on: boolean) => onChange(setGroup(value, allResources, perms, on));
  const checkProps = (state: 'all' | 'none' | 'some') => ({ checked: state === 'all', indeterminate: state === 'some' });

  return (
    <Stack gap="sm">
      <Group gap="md" align="flex-end">
        <TextInput label={t('permissions.search')} leftSection={<IconSearch size={16} aria-hidden />} value={filter} onChange={(e) => setFilter(e.currentTarget.value)} />
        <SegmentedControl
          aria-label={t('permissions.show')}
          value={mode}
          onChange={(v) => setMode(v as 'all' | 'granted')}
          data={[{ value: 'all', label: t('permissions.all') }, { value: 'granted', label: t('permissions.onlyGranted') }]}
        />
        <Button variant="subtle" onClick={() => setCollapsed(collapsed.size ? new Set() : new Set(matrix.map((m) => m.module)))}>
          {collapsed.size ? t('permissions.expandAll') : t('permissions.collapseAll')}
        </Button>
      </Group>
      <Table.ScrollContainer minWidth={760}>
        <Table aria-label={t('permissions.matrix')} withColumnBorders={false} highlightOnHover={false}>
          <Table.Thead>
            <Table.Tr>
              <Table.Th scope="col">{t('permissions.resource')}</Table.Th>
              {PERMISSION_ACTIONS.map((a) => {
                const perms = columnPerms(a);
                return (
                  <Table.Th key={a} scope="col" style={{ textAlign: 'center' }}>
                    <Checkbox
                      {...checkProps(groupState(value, perms))}
                      disabled={readOnly || perms.length === 0}
                      onChange={(e) => group(perms, e.currentTarget.checked)}
                      label={actLabel(a)}
                      aria-label={t('permissions.column', { action: actLabel(a) })}
                      labelPosition="left"
                      styles={{ root: { justifyContent: 'center' } }}
                    />
                  </Table.Th>
                );
              })}
              <Table.Th scope="col">{t('permissions.others')}</Table.Th>
            </Table.Tr>
          </Table.Thead>
          <Table.Tbody>
            {visibleModules.map((m) => {
              const isClosed = collapsed.has(m.module);
              const modPerms = m.resources.flatMap((r) => [...Object.values(r.actions), ...r.extras]);
              return [
                <Table.Tr key={m.module} style={{ background: 'var(--erp-bg-subtle)' }}>
                  <Table.Th scope="rowgroup" colSpan={PERMISSION_ACTIONS.length + 2}>
                    <Group gap="sm">
                      <Button
                        variant="subtle"
                        color="gray"
                        size="compact-sm"
                        aria-expanded={!isClosed}
                        onClick={() => setCollapsed((s) => { const n = new Set(s); if (n.has(m.module)) n.delete(m.module); else n.add(m.module); return n; })}
                        leftSection={isClosed ? <IconChevronRight size={14} aria-hidden /> : <IconChevronDown size={14} aria-hidden />}
                      >
                        {modLabel(m.module)}
                      </Button>
                      <Checkbox
                        {...checkProps(groupState(value, modPerms))}
                        disabled={readOnly}
                        onChange={(e) => group(modPerms, e.currentTarget.checked)}
                        aria-label={t('permissions.moduleAll', { name: modLabel(m.module) })}
                      />
                    </Group>
                  </Table.Th>
                </Table.Tr>,
                ...(isClosed
                  ? []
                  : m.resources.map((r) => {
                      const rowPerms = [...Object.values(r.actions), ...r.extras];
                      return (
                        <Table.Tr key={`${r.module}.${r.resource}`}>
                          <Table.Th scope="row" style={{ fontWeight: 400, paddingLeft: 32 }}>
                            <Group gap="sm" wrap="nowrap">
                              <Checkbox
                                {...checkProps(groupState(value, rowPerms))}
                                disabled={readOnly}
                                onChange={(e) => group(rowPerms, e.currentTarget.checked)}
                                aria-label={t('permissions.rowAll', { name: resLabel(r) })}
                              />
                              <span>{resLabel(r)}</span>
                            </Group>
                          </Table.Th>
                          {PERMISSION_ACTIONS.map((a) => {
                            const perm = r.actions[a];
                            return (
                              <Table.Td key={a} style={{ textAlign: 'center' }}>
                                {perm ? (
                                  <Checkbox
                                    checked={granted.has(perm.code)}
                                    disabled={readOnly}
                                    onChange={(e) => toggle(r, perm, e.currentTarget.checked)}
                                    aria-label={`${resLabel(r)}: ${actLabel(a)}`}
                                    styles={{ root: { display: 'inline-flex' } }}
                                  />
                                ) : (
                                  <Text component="span" c="dimmed" aria-label={t('permissions.na')}>—</Text>
                                )}
                              </Table.Td>
                            );
                          })}
                          <Table.Td>
                            <Group gap="sm">
                              {r.extras.map((p) => (
                                <Checkbox key={p.code} checked={granted.has(p.code)} disabled={readOnly} onChange={(e) => toggle(r, p, e.currentTarget.checked)} label={actLabel(p.action)} aria-label={`${resLabel(r)}: ${actLabel(p.action)}`} />
                              ))}
                            </Group>
                          </Table.Td>
                        </Table.Tr>
                      );
                    })),
              ];
            })}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
      {visibleModules.length === 0 && <Text c="dimmed">{t('permissions.nothing')}</Text>}
    </Stack>
  );
}
