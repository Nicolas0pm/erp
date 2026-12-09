import { useMemo, useState } from 'react';
import { Select, type SelectProps } from '@mantine/core';
import { useDebouncedValue } from '@mantine/hooks';
import { useQuery } from '@tanstack/react-query';

export interface AsyncOption {
  value: string;
  label: string;
}

export interface AsyncSelectProps extends Omit<SelectProps, 'data' | 'value' | 'onChange' | 'searchValue' | 'onSearchChange'> {
  value: string | null;
  /** Etiqueta del valor actual si no está entre los resultados (documento cargado). */
  selectedLabel?: string;
  onChange: (value: string | null, option: AsyncOption | null) => void;
  /** Búsqueda en servidor (debounce 250 ms). */
  search: (q: string) => Promise<AsyncOption[]>;
  /** Clave de caché distinta por origen (`'suppliers'`, ...). */
  cacheKey: string;
}

/** Selector con búsqueda en servidor (PartnerSelect, y base de otros). Muestra hasta 20 resultados. */
export function AsyncSelect({ value, selectedLabel, onChange, search, cacheKey, ...rest }: AsyncSelectProps) {
  const [text, setText] = useState('');
  const [q] = useDebouncedValue(text, 250);
  const query = useQuery({ queryKey: ['async-select', cacheKey, q], queryFn: () => search(q), staleTime: 30_000 });
  const [picked, setPicked] = useState<AsyncOption | null>(null);
  const known: AsyncOption | null = picked && picked.value === value ? picked : value && selectedLabel ? { value, label: selectedLabel } : null;
  const data = useMemo(() => {
    const items = query.data ?? [];
    return known && !items.some((o) => o.value === known.value) ? [known, ...items] : items;
  }, [query.data, known?.value, known?.label]); // eslint-disable-line react-hooks/exhaustive-deps -- `known` se recrea en cada render
  return (
    <Select
      {...rest}
      data={data}
      value={value}
      searchable
      filter={({ options }) => options}
      searchValue={text}
      onSearchChange={setText}
      nothingFoundMessage={query.isFetching ? '…' : rest.nothingFoundMessage}
      onChange={(v) => {
        const opt = data.find((o) => o.value === v) ?? null;
        if (opt) setPicked(opt);
        onChange(v, opt);
      }}
    />
  );
}
