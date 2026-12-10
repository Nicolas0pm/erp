import { Group, Paper, Stack, Text } from '@mantine/core';
import { IconAlertTriangle, IconCircleCheck } from '@tabler/icons-react';
import { useQueries } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { stockApi } from '@/api/docs';
import { Qty } from '@/shared/components/ValueText';
import { usePermissions } from '@/shared/hooks/usePermissions';
import type { EditorLine } from '@/shared/documents/lineTypes';
import { compareDecimal } from '@/shared/lib/money';

/** Disponibilidad de cada producto de las líneas en el almacén del pedido (referencia informativa; reserva real en el servidor). */
export function AvailabilityPanel({ lines, warehouseId, warehouseName }: { lines: EditorLine[]; warehouseId: string; warehouseName: string }) {
  const { t } = useTranslation('sales');
  const { can } = usePermissions();
  const ids = [...new Set(lines.map((l) => l.product_id).filter((x): x is string => !!x))];
  const results = useQueries({
    queries: ids.map((pid) => ({ queryKey: ['stock', 'onhand', pid, warehouseId], queryFn: () => stockApi.onHand(pid, warehouseId), enabled: !!warehouseId && can('inventory.stock.view'), staleTime: 15_000 })),
  });
  if (!can('inventory.stock.view') || !warehouseId || ids.length === 0) return null;
  return (
    <Paper p="sm" withBorder component="section" aria-label={t('availability.title', { warehouse: warehouseName })}>
      <Stack gap={4}>
        <Text fw={600} size="sm">{t('availability.title', { warehouse: warehouseName })}</Text>
        {ids.map((pid, i) => {
          const line = lines.find((l) => l.product_id === pid);
          const row = results[i]?.data?.items[0];
          const needed = lines.filter((l) => l.product_id === pid).reduce((s, l) => s + Number(l.quantity || 0), 0);
          const avail = row?.available ?? (results[i]?.isSuccess ? '0' : undefined);
          const short = avail !== undefined && compareDecimal(avail, String(needed)) < 0;
          return (
            <Group key={pid} gap="xs" wrap="nowrap">
              {avail === undefined ? <span style={{ width: 14 }} /> : short ? <IconAlertTriangle size={14} color="var(--erp-warning)" aria-label={t('availability.short')} role="img" /> : <IconCircleCheck size={14} aria-label={t('availability.ok')} role="img" />}
              <Text size="sm" style={{ flex: 1 }}>{line?.product_label || line?.description}</Text>
              <Text size="sm" c="dimmed">{t('availability.available')}: {avail !== undefined ? <Qty fixed value={avail} /> : '…'}</Text>
              <Text size="sm" c="dimmed">{t('availability.needed')}: <Qty fixed value={String(needed)} /></Text>
            </Group>
          );
        })}
      </Stack>
    </Paper>
  );
}
