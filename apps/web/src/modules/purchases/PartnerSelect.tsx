import { useCallback } from 'react';
import { partnersApi } from '@/api/endpoints';
import { AsyncSelect, type AsyncSelectProps } from '@/shared/documents/AsyncSelect';

export interface PartnerSelectProps extends Omit<AsyncSelectProps, 'search' | 'cacheKey'> {
  kind: 'customers' | 'suppliers';
}

/** Selector de proveedor o cliente con búsqueda en servidor (solo activos). */
export function PartnerSelect({ kind, ...rest }: PartnerSelectProps) {
  const search = useCallback(
    async (q: string) => {
      const page = await partnersApi(kind).list({ page: 1, page_size: 20, q, filters: { is_active: 'true' } });
      return page.items.map((p) => ({ value: p.id, label: `${p.code} · ${p.name}` }));
    },
    [kind],
  );
  return <AsyncSelect {...rest} search={search} cacheKey={`partners-${kind}`} />;
}
