import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router';
import { z } from 'zod';
import type { ListParams } from '@/api/types';

export const PAGE_SIZES = [25, 50, 100] as const;
export const DEFAULT_PAGE_SIZE = 25;

const baseSchema = z.object({
  page: z.coerce.number().int().min(1).max(100000).catch(1),
  page_size: z.coerce
    .number()
    .int()
    .refine((n) => (PAGE_SIZES as readonly number[]).includes(n))
    .catch(DEFAULT_PAGE_SIZE),
  sort: z.string().regex(/^-?[a-z_]+$/).optional().catch(undefined),
  q: z.string().max(200).optional().catch(undefined),
});

export interface UseListParams {
  params: ListParams;
  setPage: (page: number) => void;
  setPageSize: (size: number) => void;
  setSort: (sort: string | undefined) => void;
  setSearch: (q: string) => void;
  setFilter: (key: string, value: string | undefined) => void;
  clearFilters: () => void;
  activeFilterCount: number;
}

/**
 * Estado del listado sincronizado con la URL (?page=&page_size=&sort=&q=&<filtros>), validado con Zod.
 * `filterKeys` son los parámetros de filtro admitidos; `defaults` se aplican cuando la URL no los trae.
 */
export function useListParams(filterKeys: readonly string[] = [], defaults: Record<string, string> = {}): UseListParams {
  const [sp, setSp] = useSearchParams();
  const spKey = sp.toString();
  // Claves estables (los arrays/objetos que llegan pueden cambiar de identidad en cada render).
  const keysId = filterKeys.join(',');
  const defaultsId = JSON.stringify(defaults);

  const params = useMemo<ListParams>(() => {
    const keys = keysId === '' ? [] : keysId.split(',');
    const defs = JSON.parse(defaultsId) as Record<string, string>;
    const raw = Object.fromEntries(new URLSearchParams(spKey));
    const base = baseSchema.parse(raw);
    const filters: Record<string, string> = {};
    for (const k of keys) {
      const v = raw[k] ?? defs[k];
      if (v !== undefined && v !== '') filters[k] = v;
    }
    return { page: base.page, page_size: base.page_size, sort: base.sort, q: base.q, filters };
  }, [spKey, keysId, defaultsId]);

  const update = useCallback(
    (mutate: (next: URLSearchParams) => void) => {
      setSp(
        (prev) => {
          const next = new URLSearchParams(prev);
          mutate(next);
          return next;
        },
        { replace: true },
      );
    },
    [setSp],
  );

  const setPage = useCallback((page: number) => update((n) => n.set('page', String(page))), [update]);
  const setPageSize = useCallback(
    (size: number) =>
      update((n) => {
        n.set('page_size', String(size));
        n.set('page', '1');
      }),
    [update],
  );
  const setSort = useCallback(
    (sort: string | undefined) =>
      update((n) => {
        if (sort) n.set('sort', sort);
        else n.delete('sort');
        n.set('page', '1');
      }),
    [update],
  );
  const setSearch = useCallback(
    (q: string) =>
      update((n) => {
        if (q) n.set('q', q);
        else n.delete('q');
        n.set('page', '1');
      }),
    [update],
  );
  const setFilter = useCallback(
    (key: string, value: string | undefined) =>
      update((n) => {
        const defs = JSON.parse(defaultsId) as Record<string, string>;
        // Un valor vacío explícito se conserva si hay un valor por defecto (p. ej. "Todos").
        if (value === undefined || value === '') {
          if (defs[key] !== undefined) n.set(key, '');
          else n.delete(key);
        } else n.set(key, value);
        n.set('page', '1');
      }),
    [update, defaultsId],
  );
  const clearFilters = useCallback(
    () =>
      update((n) => {
        const defs = JSON.parse(defaultsId) as Record<string, string>;
        for (const k of keysId === '' ? [] : keysId.split(',')) {
          if (defs[k] !== undefined) n.set(k, '');
          else n.delete(k);
        }
        n.delete('q');
        n.set('page', '1');
      }),
    [update, keysId, defaultsId],
  );

  const activeFilterCount = Object.keys(params.filters).length;
  return { params, setPage, setPageSize, setSort, setSearch, setFilter, clearFilters, activeFilterCount };
}
