import { Anchor, Button, Group, Paper, Skeleton, Stack, Text } from '@mantine/core';
import { IconFileInvoice, IconPackageImport, IconReceipt, IconShoppingCart, IconAdjustments, IconCash, IconFileText, IconTruckDelivery } from '@tabler/icons-react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import type { RelatedDocRef } from '@/api/types';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { DateText } from '@/shared/components/ValueText';
import { isKnownStatus, toStatusCode } from './docStatus';

/** Ruta de la ficha de cada tipo de documento (ampliable en la Fase C con ventas). */
export const DOC_ROUTES: Record<string, string> = {
  purchase_order: '/purchases/orders',
  purchase_receipt: '/purchases/receipts',
  supplier_invoice: '/purchases/invoices',
  inventory_adjustment: '/inventory/adjustments',
  payment: '/treasury/payments',
  sales_quote: '/sales/quotes',
  sales_order: '/sales/orders',
  sales_delivery: '/sales/deliveries',
  sales_invoice: '/sales/invoices',
  sales_credit_note: '/sales/invoices',
};
const ICONS: Record<string, typeof IconReceipt> = {
  purchase_order: IconShoppingCart, purchase_receipt: IconPackageImport, supplier_invoice: IconFileInvoice,
  inventory_adjustment: IconAdjustments, payment: IconCash,
  sales_quote: IconFileText, sales_order: IconShoppingCart, sales_delivery: IconTruckDelivery, sales_invoice: IconFileInvoice, sales_credit_note: IconFileInvoice,
};

export function docHref(r: Pick<RelatedDocRef, 'type' | 'id'>): string | null {
  const base = DOC_ROUTES[r.type];
  return base ? `${base}/${r.id}` : null;
}

function Item({ r }: { r: RelatedDocRef }) {
  const { t } = useTranslation('docs');
  const Icon = ICONS[r.type] ?? IconReceipt;
  const href = docHref(r);
  const label = r.number ?? t('related.noNumber');
  return (
    <Group gap="xs" wrap="nowrap" align="center">
      <Icon size={16} aria-hidden />
      <Text size="sm" c="dimmed">{t(`related.types.${r.type}`, { defaultValue: r.type })}</Text>
      {href ? <Anchor component={Link} to={href} size="sm" fw={500}>{label}</Anchor> : <Text size="sm" fw={500}>{label}</Text>}
      <StatusBadge code={toStatusCode(r.status)} label={isKnownStatus(r.status) ? undefined : r.status} />
      <Text size="xs" c="dimmed"><DateText value={r.date} /></Text>
    </Group>
  );
}

export interface RelatedDocumentsProps {
  /** Tipo y id del documento para consultar `GET /documents/{type}/{id}/related`. */
  docType: string;
  docId: string;
  /** Alternativa sin petición: referencias ya presentes en el documento (`related`). */
  fallback?: RelatedDocRef[];
  load: (type: string, id: string) => Promise<{ origin: RelatedDocRef[]; targets: RelatedDocRef[] }>;
}

/** Panel "Documentos relacionados": origen y destinos con enlace, estado y fecha (trazabilidad). */
export function RelatedDocuments({ docType, docId, fallback, load }: RelatedDocumentsProps) {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const q = useQuery({ queryKey: ['related', docType, docId], queryFn: () => load(docType, docId), retry: false });
  const origin = q.data?.origin ?? [];
  const targets = q.data?.targets ?? fallback ?? [];
  return (
    <Paper p="md" withBorder component="aside" aria-label={t('related.title')}>
      <Stack gap="xs">
        <Text fw={600}>{t('related.title')}</Text>
        {q.isLoading && <Stack gap={6} aria-busy="true"><Skeleton height={18} /><Skeleton height={18} /><Skeleton height={18} /></Stack>}
        {q.isError && fallback === undefined && (
          <Group gap="xs">
            <Text size="sm" c="var(--erp-danger-fg)" role="alert">{t('related.error')}</Text>
            <Button size="compact-xs" variant="default" onClick={() => void q.refetch()}>{tc('actions.retry')}</Button>
          </Group>
        )}
        {!q.isLoading && origin.length === 0 && targets.length === 0 && !(q.isError && fallback === undefined) && <Text size="sm" c="dimmed">{t('related.empty')}</Text>}
        {origin.length > 0 && <Stack gap={4}><Text size="xs" fw={600} c="dimmed">{t('related.origin')}</Text>{origin.map((r) => <Item key={`${r.type}-${r.id}`} r={r} />)}</Stack>}
        {targets.length > 0 && <Stack gap={4}><Text size="xs" fw={600} c="dimmed">{t('related.targets')}</Text>{targets.map((r) => <Item key={`${r.type}-${r.id}`} r={r} />)}</Stack>}
      </Stack>
    </Paper>
  );
}
