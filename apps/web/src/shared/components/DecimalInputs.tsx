import { useId, useState, type ReactNode, type Ref } from 'react';
import { TextInput, type TextInputProps } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { formatDecimal, normalizeDecimalInput, roundDecimal, compareDecimal } from '@/shared/lib/money';

function decimalSeparator(locale: string): string {
  return new Intl.NumberFormat(locale).formatToParts(1.1).find((p) => p.type === 'decimal')?.value ?? ',';
}

export interface DecimalInputProps extends Omit<TextInputProps, 'value' | 'onChange' | 'type' | 'rightSection'> {
  /** Valor en formato API ("1234.50") o "" si está vacío. Nunca number. */
  value: string;
  onValueChange: (value: string) => void;
  decimals?: number;
  /** Decimales mínimos al mostrar (por defecto = `decimals`): 2 a 6 muestra "10,50" y "0,123456". */
  minDecimals?: number;
  locale?: string;
  allowNegative?: boolean;
  /** Valor mínimo (inclusive, o exclusivo con `minExclusive`). */
  min?: string;
  minExclusive?: boolean;
  max?: string;
  suffix?: ReactNode;
  invalidMessage?: string;
  minMessage?: string;
  inputRef?: Ref<HTMLInputElement>;
}

/**
 * Campo de importe/cantidad: texto con inputmode decimal, acepta coma o punto, trabaja con
 * cadenas decimales (big.js) y emite siempre "1234.50". Al perder el foco formatea con los decimales.
 */
export function DecimalInput({
  value, onValueChange, decimals = 2, minDecimals, locale = 'es-ES', allowNegative = false, min, minExclusive = false, max,
  suffix, invalidMessage, minMessage, error, onFocus, onBlur, id, inputRef, ...rest
}: DecimalInputProps) {
  const { t } = useTranslation();
  const autoId = useId();
  const [focused, setFocused] = useState(false);
  const [text, setText] = useState('');
  const [touchedInvalid, setTouchedInvalid] = useState(false);

  const sep = decimalSeparator(locale);
  const shown = focused ? text : value === '' ? '' : formatDecimal(value, locale, Math.min(minDecimals ?? decimals, decimals), decimals);

  let internalError: string | undefined;
  if (touchedInvalid) internalError = invalidMessage ?? t('fields.invalidAmount');
  else if (value !== '' && min !== undefined) {
    const c = compareDecimal(value, min);
    if (c < 0 || (minExclusive && c === 0)) internalError = minMessage ?? t('fields.belowMin');
  }
  if (value !== '' && max !== undefined && compareDecimal(value, max) > 0) internalError = t('fields.aboveMax');

  return (
    <TextInput
      {...rest}
      ref={inputRef}
      id={id ?? autoId}
      inputMode="decimal"
      autoComplete="off"
      value={shown}
      error={error ?? internalError}
      rightSection={suffix ? <span style={{ paddingRight: 8, color: 'var(--erp-text-dim)', fontSize: 'var(--erp-fs-sm)' }}>{suffix}</span> : undefined}
      rightSectionWidth={suffix ? 'auto' : undefined}
      rightSectionPointerEvents="none"
      classNames={{ input: 'erp-num' }}
      styles={{ input: { textAlign: 'right', fontVariantNumeric: 'tabular-nums' } }}
      onFocus={(e) => {
        setFocused(true);
        setTouchedInvalid(false);
        setText(value === '' ? '' : value.replace('.', sep));
        onFocus?.(e);
      }}
      onChange={(e) => {
        const raw = e.currentTarget.value;
        setText(raw);
        if (raw.trim() === '') {
          onValueChange('');
          return;
        }
        const n = normalizeDecimalInput(raw, { allowNegative });
        if (n !== null) onValueChange(n);
      }}
      onBlur={(e) => {
        setFocused(false);
        const raw = text.trim();
        if (raw === '') {
          setTouchedInvalid(false);
        } else {
          const n = normalizeDecimalInput(raw, { allowNegative });
          if (n === null) setTouchedInvalid(true);
          else {
            setTouchedInvalid(false);
            onValueChange(roundDecimal(n, decimals));
          }
        }
        onBlur?.(e);
      }}
      onWheel={(e) => e.currentTarget.blur()}
    />
  );
}

export interface MoneyInputProps extends Omit<DecimalInputProps, 'suffix'> {
  /** Símbolo o código de moneda (no editable). */
  currency?: string;
}
export function MoneyInput({ currency, ...p }: MoneyInputProps) {
  return <DecimalInput {...p} suffix={currency} />;
}

export interface QuantityInputProps extends Omit<DecimalInputProps, 'suffix'> {
  /** Código de la unidad (sufijo). */
  uom?: string;
}
/** Cantidad: con `min` y `minExclusive` -> "La cantidad debe ser mayor que 0". */
export function QuantityInput({ uom, decimals = 0, ...p }: QuantityInputProps) {
  const { t } = useTranslation();
  return <DecimalInput minMessage={t('fields.qtyPositive')} {...p} decimals={decimals} suffix={uom} />;
}

export function PercentInput(p: Omit<DecimalInputProps, 'suffix' | 'decimals' | 'min' | 'max'>) {
  return <DecimalInput {...p} decimals={2} min="0" max="100" suffix="%" />;
}
