import { z } from 'zod';
import { compareDecimal, isValidDecimal } from './money';

/** '' -> null (campos opcionales de texto que la API espera como null). */
export const blankToNull = (v: string | null | undefined): string | null => {
  const t = (v ?? '').trim();
  return t === '' ? null : t;
};
/** '' -> undefined (se omite del payload). */
export const blankToUndef = (v: string | null | undefined): string | undefined => blankToNull(v) ?? undefined;

export interface DecimalOptions {
  required?: boolean;
  min?: string;
  max?: string;
  minExclusive?: boolean;
  allowNegative?: boolean;
}

/** Decimal como cadena ("" si vacío y opcional). Los mensajes son claves i18n `validation.*`. */
export function decimalString(opts: DecimalOptions = {}) {
  return z.string().superRefine((v, ctx) => {
    if (v === '') {
      if (opts.required) ctx.addIssue({ code: 'custom', message: 'validation.required' });
      return;
    }
    if (!isValidDecimal(v) || (!opts.allowNegative && v.startsWith('-'))) {
      ctx.addIssue({ code: 'custom', message: 'validation.decimal' });
      return;
    }
    if (opts.min !== undefined) {
      const c = compareDecimal(v, opts.min);
      if (c < 0 || (opts.minExclusive && c === 0)) ctx.addIssue({ code: 'custom', message: opts.minExclusive ? 'validation.positive' : 'validation.belowMin' });
    }
    if (opts.max !== undefined && compareDecimal(v, opts.max) > 0) ctx.addIssue({ code: 'custom', message: 'validation.aboveMax' });
  });
}

export const requiredText = (max = 255) => z.string().trim().min(1, 'validation.required').max(max, 'validation.tooLong');
export const optionalText = (max = 255) => z.string().trim().max(max, 'validation.tooLong');
export const optionalEmail = () => z.string().trim().refine((v) => v === '' || z.email().safeParse(v).success, 'validation.email');
