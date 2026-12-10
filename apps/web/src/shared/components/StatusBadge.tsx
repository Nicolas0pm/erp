import type { ComponentType } from 'react';
import { Badge } from '@mantine/core';
import {
  IconBan, IconCheck, IconCircleDashed, IconClock, IconFileInvoice, IconLock, IconSend, IconTruckDelivery,
  IconAlertTriangle, IconCircleCheck, IconHourglassEmpty,
} from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';

export type StatusCode =
  | 'draft' | 'sent' | 'confirmed' | 'partial' | 'delivered' | 'invoiced' | 'paid' | 'overdue' | 'expired'
  | 'cancelled' | 'closed' | 'active' | 'inactive' | 'locked' | 'system' | 'custom'
  | 'accepted' | 'rejected' | 'validated' | 'received' | 'received_partial' | 'posted' | 'pending';

interface Token {
  fg: string;
  bg: string;
  icon: ComponentType<{ size?: number; 'aria-hidden'?: boolean }>;
}

const st = (name: string, icon: Token['icon']): Token => ({
  fg: `var(--erp-st-${name}-fg)`,
  bg: `var(--erp-st-${name}-bg)`,
  icon,
});

/** Mapa tipado estado -> tokens verificados (docs/07 §3.2). */
export const statusTokens: Record<StatusCode, Token> = {
  draft: st('draft', IconCircleDashed),
  sent: st('sent', IconSend),
  confirmed: st('confirmed', IconCheck),
  partial: st('partial', IconHourglassEmpty),
  delivered: st('delivered', IconTruckDelivery),
  invoiced: st('invoiced', IconFileInvoice),
  paid: st('paid', IconCircleCheck),
  overdue: st('overdue', IconAlertTriangle),
  expired: st('expired', IconClock),
  cancelled: st('cancelled', IconBan),
  closed: st('closed', IconLock),
  active: st('paid', IconCircleCheck),
  inactive: st('cancelled', IconBan),
  locked: st('overdue', IconLock),
  system: st('confirmed', IconLock),
  custom: st('draft', IconCircleDashed),
  accepted: st('paid', IconCircleCheck),
  rejected: st('cancelled', IconBan),
  validated: st('confirmed', IconCheck),
  received: st('delivered', IconTruckDelivery),
  received_partial: st('partial', IconHourglassEmpty),
  posted: st('paid', IconCircleCheck),
  pending: st('sent', IconHourglassEmpty),
};

export interface StatusBadgeProps {
  code: StatusCode;
  /** Texto a mostrar; por defecto, la traducción de `status.<code>`. */
  label?: string;
  size?: 'sm' | 'md';
}

/** Insignia de estado: icono decorativo + texto; no depende solo del color. */
export function StatusBadge({ code, label, size = 'sm' }: StatusBadgeProps) {
  const { t } = useTranslation();
  const tok = statusTokens[code];
  const Icon = tok.icon;
  return (
    <Badge
      className="erp-badge"
      size={size}
      variant="filled"
      styles={{ root: { color: tok.fg, background: tok.bg } }}
      leftSection={<Icon size={size === 'sm' ? 12 : 14} aria-hidden />}
      data-status={code}
    >
      {label ?? t(`status.${code}`)}
    </Badge>
  );
}
