import type { ReactNode } from 'react';
import { Alert, Anchor, Button, Group, Menu, Stack, Text, Title, Tooltip } from '@mantine/core';
import { IconDots } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { useReadOnly } from '@/shared/hooks/useReadOnly';

export interface DocAction {
  key: string;
  label: string;
  onClick: () => void;
  icon?: ReactNode;
  loading?: boolean;
  disabled?: boolean;
  /** Motivo si la acción está bloqueada por regla (no por permiso): se muestra como tooltip. */
  disabledReason?: string;
  /** Oculta la acción (sin permiso o no aplica). */
  hidden?: boolean;
  /** Destructiva: va al final del menú, en rojo. */
  danger?: boolean;
}

export interface DocumentHeaderProps {
  back: { label: string; to: string };
  /** Tipo de documento ("Orden de compra"). */
  typeLabel: string;
  number: string | null | undefined;
  /** Título si aún no hay número, p. ej. "(borrador)". */
  numberless?: string;
  cancelled?: boolean;
  /** Insignias de estado (principal + derivadas). */
  badges?: ReactNode;
  /** Resumen en una línea: tercero, fecha, vencimiento, total. */
  summary?: ReactNode[];
  /** Una sola acción primaria destacada. */
  primary?: DocAction;
  /** Otras acciones visibles como botón (p. ej. Guardar). */
  buttons?: DocAction[];
  /** Menú ⋯ (secundarias; las destructivas al final). */
  menu?: DocAction[];
  /** Franja informativa según el estado. */
  notice?: ReactNode;
  /** Error de una transición (409...). */
  error?: ReactNode;
  /** Deshabilita las acciones mientras se ejecuta una. */
  busy?: boolean;
}

function ActionButton({ a, variant, busy }: { a: DocAction; variant: 'filled' | 'default'; busy?: boolean }) {
  const btn = (
    <Button variant={variant} leftSection={a.icon} loading={a.loading} disabled={a.disabled || (busy && !a.loading)} onClick={a.onClick}>
      {a.label}
    </Button>
  );
  return a.disabled && a.disabledReason ? <Tooltip label={a.disabledReason}><span>{btn}</span></Tooltip> : btn;
}

/** Cabecera fija de documento: migas, título con número, insignias de estado, resumen, acción primaria y menú (docs/07 §5.3). */
export function DocumentHeader({
  back, typeLabel, number, numberless, cancelled, badges, summary = [], primary, buttons = [], menu = [], notice, error, busy,
}: DocumentHeaderProps) {
  const { t } = useTranslation('docs');
  const readOnly = useReadOnly();
  // En modo demo solo quedan las acciones de lectura (PDF), vengan o no con permiso.
  const visible = (a: DocAction) => !a.hidden && (!readOnly || a.key === 'pdf');
  const items = menu.filter(visible);
  const normal = items.filter((m) => !m.danger);
  const danger = items.filter((m) => m.danger);
  return (
    <Stack gap="xs" mb="md" style={{ position: 'sticky', top: 'var(--erp-header-h)', zIndex: 'var(--erp-z-sticky)' as unknown as number, background: 'var(--mantine-color-body)', paddingBlock: 8 }}>
      <Anchor component={Link} to={back.to} size="sm">‹ {back.label}</Anchor>
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
        <Stack gap={4} style={{ minWidth: 0 }}>
          <Group gap="sm" align="center">
            <Title order={1} fz="var(--erp-fs-xl)" td={cancelled && number ? 'line-through' : undefined}>
              {typeLabel} {number ?? numberless}
            </Title>
            {badges}
          </Group>
          {summary.length > 0 && (
            <Group gap={6} c="dimmed" fz="sm">
              {summary.map((s, i) => (
                <Group key={i} gap={6}>
                  {i > 0 && <Text component="span" aria-hidden>·</Text>}
                  <span>{s}</span>
                </Group>
              ))}
            </Group>
          )}
        </Stack>
        <Group gap="sm" role="group" aria-label={t('doc.actions')}>
          {buttons.filter(visible).map((b) => <ActionButton key={b.key} a={b} variant="default" busy={busy} />)}
          {primary && visible(primary) && <ActionButton a={primary} variant="filled" busy={busy} />}
          {items.length > 0 && (
            <Menu position="bottom-end" withinPortal>
              <Menu.Target>
                <Button variant="default" px={10} aria-label={t('doc.moreActions')} disabled={busy}><IconDots size={18} aria-hidden /></Button>
              </Menu.Target>
              <Menu.Dropdown>
                {normal.map((m) => (
                  <Menu.Item key={m.key} leftSection={m.icon} disabled={m.disabled} onClick={m.onClick} title={m.disabledReason}>{m.label}</Menu.Item>
                ))}
                {normal.length > 0 && danger.length > 0 && <Menu.Divider />}
                {danger.map((m) => (
                  <Menu.Item key={m.key} color="red" leftSection={m.icon} disabled={m.disabled} onClick={m.onClick} title={m.disabledReason}>{m.label}</Menu.Item>
                ))}
              </Menu.Dropdown>
            </Menu>
          )}
        </Group>
      </Group>
      {notice && <Alert color="blue" variant="light" role="status">{notice}</Alert>}
      {error && <Alert color="red" role="alert">{error}</Alert>}
    </Stack>
  );
}
