import Big from 'big.js';

// Redondeo "half up" (lejos de cero en .5), el habitual en facturación.
Big.RM = Big.roundHalfUp;

const DECIMAL_RE = /^-?\d+(\.\d+)?$/;

/**
 * Normaliza lo que teclea el usuario ("1234,5", "1234.5", "1 234,50") a "1234.5".
 * Devuelve null si no es un decimal válido (letras, más de un separador decimal, signo si no se admite).
 */
export function normalizeDecimalInput(text: string, opts: { allowNegative?: boolean } = {}): string | null {
  const t = text.trim().replace(/[\s\u00a0]/g, '');
  if (t === '') return null;
  const seps = t.match(/[.,]/g) ?? [];
  if (seps.length > 1) return null;
  const dot = t.replace(',', '.');
  if (!DECIMAL_RE.test(dot)) return null;
  if (!opts.allowNegative && dot.startsWith('-')) return null;
  return dot;
}

/** Redondea una cadena decimal a `decimals` y la devuelve como cadena ("1234.50"). Nunca pasa por number. */
export function roundDecimal(value: string, decimals: number): string {
  return new Big(value).round(decimals).toFixed(decimals);
}

export function isValidDecimal(value: string | null | undefined): value is string {
  return typeof value === 'string' && DECIMAL_RE.test(value);
}

export function compareDecimal(a: string, b: string): -1 | 0 | 1 {
  return new Big(a).cmp(b) as -1 | 0 | 1;
}

export function addDecimal(a: string, b: string): string {
  return new Big(a).plus(b).toString();
}

export function sumDecimals(values: readonly string[]): string {
  return values.reduce((acc, v) => acc.plus(v), new Big(0)).toString();
}

/** Formatea una cadena decimal según el locale, sin convertirla a number (Intl admite cadenas decimales exactas). */
export function formatDecimal(value: string, locale: string, minDecimals: number, maxDecimals = minDecimals): string {
  const rounded = new Big(value).round(maxDecimals).toFixed(maxDecimals);
  const fmt = new Intl.NumberFormat(locale, {
    minimumFractionDigits: minDecimals,
    maximumFractionDigits: maxDecimals,
    useGrouping: true,
  });
  return fmt.format(rounded as unknown as number).replace('-', '−');
}

export function isNegative(value: string): boolean {
  return new Big(value).lt(0);
}
