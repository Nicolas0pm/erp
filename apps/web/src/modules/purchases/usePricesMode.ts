import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { computeTotals } from '@/shared/documents/calc';
import type { EditorLine } from '@/shared/documents/lineTypes';

/**
 * Cambio del conmutador "Precios": con líneas ya introducidas avisa de que los precios no se recalculan
 * y de cómo cambia el total (docs/07 §5.6). Devuelve `true` si se aplica el cambio.
 */
export function usePricesModeChange(lines: EditorLine[], current: boolean) {
  const { t } = useTranslation('docs');
  const confirm = useConfirm();
  const f = useCompanyFormat();
  return useCallback(
    async (next: boolean): Promise<boolean> => {
      if (next === current) return true;
      if (lines.length === 0) return true;
      const before = computeTotals(lines, { pricesIncludeTax: current }).total;
      const after = computeTotals(lines, { pricesIncludeTax: next }).total;
      return confirm({
        title: t('fields.pricesChangeTitle'),
        message: t(next ? 'fields.pricesChangeToIncl' : 'fields.pricesChangeToExcl', { before: f.money(before), after: f.money(after) }),
        confirmLabel: t('fields.pricesChangeConfirm'),
      });
    },
    [lines, current, confirm, t, f],
  );
}
