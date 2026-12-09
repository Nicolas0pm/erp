import { useEffect, useId, useRef, useState } from 'react';
import { Loader, Popover, Text, TextInput } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import type { LineProductService, ProductHit } from './lineTypes';

export interface ProductComboboxProps {
  service: Pick<LineProductService, 'search' | 'lookup'>;
  /** Texto del producto ya elegido (celda de una línea existente). */
  value?: string;
  onPick: (hit: ProductHit) => void;
  invalid?: boolean;
  ariaLabel: string;
  placeholder?: string;
  disabled?: boolean;
}

/**
 * Selector de producto con búsqueda en servidor (debounce 250 ms, máx. 20 resultados) y alta por código exacto:
 * teclear un SKU/código de barras y pulsar Enter sin resultado resaltado hace `lookup` (escáner). Patrón ARIA combobox.
 * Si no maneja Enter (celda sin cambios), deja que el evento suba a la rejilla.
 */
export function ProductCombobox({ service, value = '', onPick, invalid, ariaLabel, placeholder, disabled }: ProductComboboxProps) {
  const { t } = useTranslation('docs');
  const listId = useId();
  const [text, setText] = useState('');
  const [typed, setTyped] = useState(false);
  const [open, setOpen] = useState(false);
  const [hits, setHits] = useState<ProductHit[]>([]);
  const [active, setActive] = useState(-1);
  const [loading, setLoading] = useState(false);
  const [notFound, setNotFound] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const shown = typed ? text : value;
  const visible = typed ? hits : [];

  useEffect(() => {
    if (!typed || text.trim().length < 1) return;
    const ctrl = new AbortController();
    const timer = setTimeout(() => {
      setLoading(true);
      service
        .search(text.trim(), ctrl.signal)
        .then((r) => {
          if (ctrl.signal.aborted) return;
          setHits(r.slice(0, 20));
          setActive(r.length > 0 ? 0 : -1);
          setOpen(true);
        })
        .catch(() => undefined)
        .finally(() => !ctrl.signal.aborted && setLoading(false));
    }, 250);
    return () => {
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [text, typed, service]);

  const pick = (hit: ProductHit) => {
    setOpen(false);
    setHits([]);
    setNotFound(null);
    setTyped(false);
    setText('');
    onPick(hit);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' && open && visible.length > 0) {
      e.preventDefault();
      e.stopPropagation();
      setActive((a) => Math.min(visible.length - 1, a + 1));
    } else if (e.key === 'ArrowUp' && open && visible.length > 0) {
      e.preventDefault();
      e.stopPropagation();
      setActive((a) => Math.max(0, a - 1));
    } else if (e.key === 'Escape' && open) {
      e.stopPropagation();
      setOpen(false);
    } else if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) {
      const hit = open ? visible[active] : undefined;
      if (hit) {
        e.preventDefault();
        e.stopPropagation();
        pick(hit);
      } else if (typed && text.trim() !== '') {
        e.preventDefault();
        e.stopPropagation();
        const code = text.trim();
        setLoading(true);
        service
          .lookup(code)
          .then((h) => {
            if (h) pick(h);
            else setNotFound(code);
          })
          .catch(() => setNotFound(code))
          .finally(() => setLoading(false));
      }
    }
  };

  return (
    <>
    <Popover opened={open && visible.length > 0} position="bottom-start" withinPortal width="target" shadow="md" trapFocus={false} returnFocus={false}>
      <Popover.Target>
        <TextInput
          ref={inputRef}
          value={shown}
          size="xs"
          disabled={disabled}
          placeholder={placeholder}
          aria-label={ariaLabel}
          role="combobox"
          aria-expanded={open && visible.length > 0}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={open && active >= 0 ? `${listId}-${active}` : undefined}
          aria-invalid={invalid || notFound !== null || undefined}
          error={invalid || notFound !== null}
          autoComplete="off"
          rightSection={loading ? <Loader size={12} /> : undefined}
          onChange={(e) => {
            setText(e.currentTarget.value);
            setTyped(true);
            setNotFound(null);
          }}
          onKeyDown={onKeyDown}
          onBlur={() => {
            setTimeout(() => setOpen(false), 120);
            setTyped(false);
          }}
          onFocus={(e) => e.currentTarget.select()}
        />
      </Popover.Target>
      <Popover.Dropdown p={4}>
        <div role="listbox" id={listId} aria-label={t('lines.productResults')}>
          {visible.map((h, i) => (
            <div
              key={h.id}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              tabIndex={-1}
              onMouseDown={(e) => {
                e.preventDefault();
                pick(h);
              }}
              onMouseEnter={() => setActive(i)}
              style={{ padding: '6px 8px', cursor: 'pointer', borderRadius: 4, background: i === active ? 'var(--mantine-color-default-hover)' : undefined }}
            >
              <Text size="sm" component="span" ff="monospace">{h.sku}</Text> <Text size="sm" component="span">{h.name}</Text>
            </div>
          ))}
        </div>
      </Popover.Dropdown>
    </Popover>
    {notFound !== null && (
      <Text size="xs" c="var(--erp-danger-fg)" role="alert">{t('lines.codeNotFound', { code: notFound })}</Text>
    )}
    </>
  );
}
