import type { ReactNode } from 'react';
import { Group, Menu, Button } from '@mantine/core';
import { DateInput } from '@mantine/dates';
import { IconCalendar } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { dayjs } from '@/shared/lib/dates';

export interface DateFieldProps {
  label?: string;
  /** YYYY-MM-DD o null. */
  value: string | null;
  onChange: (value: string | null) => void;
  /** Formato visible (dayjs), p. ej. DD/MM/YYYY. */
  format?: string;
  /** Fecha de hoy en la zona de la empresa (YYYY-MM-DD). */
  today?: string;
  min?: string;
  max?: string;
  error?: string;
  required?: boolean;
  disabled?: boolean;
  clearable?: boolean;
  description?: ReactNode;
  placeholder?: string;
  id?: string;
}

/** Fecha con escritura libre, calendario y atajos: T = hoy, +/- = día siguiente/anterior. */
export function DateField({ value, onChange, format = 'DD/MM/YYYY', today, min, max, clearable = true, ...rest }: DateFieldProps) {
  const { t } = useTranslation();
  const now = today ?? dayjs().format('YYYY-MM-DD');
  return (
    <DateInput
      {...rest}
      value={value}
      onChange={(v) => onChange(v ?? null)}
      valueFormat={format}
      minDate={min}
      maxDate={max}
      clearable={clearable}
      placeholder={rest.placeholder ?? format.toLowerCase()}
      leftSection={<IconCalendar size={16} aria-hidden />}
      aria-keyshortcuts="T + -"
      onKeyDown={(e) => {
        const k = e.key.toLowerCase();
        if (k === 't') {
          e.preventDefault();
          onChange(now);
        } else if (k === '+' || k === '-') {
          e.preventDefault();
          const base = dayjs(value ?? now, 'YYYY-MM-DD');
          onChange(base.add(k === '+' ? 1 : -1, 'day').format('YYYY-MM-DD'));
        }
      }}
      aria-label={rest.label ? undefined : t('fields.date')}
    />
  );
}

export type DatePreset = 'today' | 'thisMonth' | 'lastMonth' | 'quarter' | 'year';

/** Rango (inclusive) de cada preset. El "ejercicio" se aproxima por el año natural. */
export function computePreset(preset: DatePreset, now: dayjs.Dayjs = dayjs()): { from: string; to: string } {
  const f = (d: dayjs.Dayjs) => d.format('YYYY-MM-DD');
  switch (preset) {
    case 'today':
      return { from: f(now), to: f(now) };
    case 'thisMonth':
      return { from: f(now.startOf('month')), to: f(now.endOf('month')) };
    case 'lastMonth': {
      const m = now.subtract(1, 'month');
      return { from: f(m.startOf('month')), to: f(m.endOf('month')) };
    }
    case 'quarter': {
      const qStart = now.month(Math.floor(now.month() / 3) * 3).startOf('month');
      return { from: f(qStart), to: f(qStart.add(2, 'month').endOf('month')) };
    }
    case 'year':
      return { from: f(now.startOf('year')), to: f(now.endOf('year')) };
  }
}

export interface DateRangeFieldProps {
  label: string;
  from: string | null;
  to: string | null;
  onChange: (range: { from: string | null; to: string | null }) => void;
  format?: string;
  today?: string;
}

export function DateRangeField({ label, from, to, onChange, format, today }: DateRangeFieldProps) {
  const { t } = useTranslation();
  const presets: DatePreset[] = ['today', 'thisMonth', 'lastMonth', 'quarter', 'year'];
  return (
    <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
      <legend style={{ fontSize: 'var(--erp-fs-sm)', fontWeight: 500, marginBottom: 4 }}>{label}</legend>
      <Group gap="xs" align="flex-end" wrap="nowrap">
        <DateField label={t('fields.from')} value={from} onChange={(v) => onChange({ from: v, to })} format={format} today={today} max={to ?? undefined} />
        <DateField label={t('fields.to')} value={to} onChange={(v) => onChange({ from, to: v })} format={format} today={today} min={from ?? undefined} />
        <Menu>
          <Menu.Target>
            <Button variant="default">{t('fields.presets')}</Button>
          </Menu.Target>
          <Menu.Dropdown>
            {presets.map((p) => (
              <Menu.Item
                key={p}
                onClick={() => {
                  const r = computePreset(p, today ? dayjs(today, 'YYYY-MM-DD') : dayjs());
                  onChange({ from: r.from, to: r.to });
                }}
              >
                {t(`fields.preset.${p}`)}
              </Menu.Item>
            ))}
          </Menu.Dropdown>
        </Menu>
      </Group>
    </fieldset>
  );
}
