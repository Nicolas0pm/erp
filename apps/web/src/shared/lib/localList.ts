import type { ListParams, Page } from '@/api/types';

export interface LocalListConfig<Row> {
  /** Texto en el que busca `q` (se compara en minúsculas, sin acentos). */
  searchText?: (row: Row) => string;
  /** Valor ordenable por clave de `sort`. */
  sorters?: Record<string, (row: Row) => string | number | boolean | null | undefined>;
  /** Filtros por clave: devuelve true si la fila cumple el valor. */
  filters?: Record<string, (row: Row, value: string) => boolean>;
}

const fold = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

/** Emula la paginación, orden y filtros del servidor para endpoints que devuelven un array simple. */
export function localPage<Row>(items: readonly Row[], params: ListParams, cfg: LocalListConfig<Row> = {}): Page<Row> {
  let rows = [...items];
  if (params.q && cfg.searchText) {
    const needle = fold(params.q);
    rows = rows.filter((r) => fold(cfg.searchText?.(r) ?? '').includes(needle));
  }
  for (const [k, v] of Object.entries(params.filters)) {
    const f = cfg.filters?.[k];
    if (f) rows = rows.filter((r) => f(r, v));
  }
  if (params.sort) {
    const desc = params.sort.startsWith('-');
    const key = desc ? params.sort.slice(1) : params.sort;
    const get = cfg.sorters?.[key];
    if (get) {
      rows.sort((a, b) => {
        const x = get(a);
        const y = get(b);
        const c = x == null ? (y == null ? 0 : -1) : y == null ? 1 : typeof x === 'string' && typeof y === 'string' ? x.localeCompare(y, 'es', { numeric: true }) : x < y ? -1 : x > y ? 1 : 0;
        return desc ? -c : c;
      });
    }
  }
  const start = (params.page - 1) * params.page_size;
  return { items: rows.slice(start, start + params.page_size), total: rows.length, page: params.page, page_size: params.page_size };
}
