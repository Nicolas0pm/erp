import { isApiError } from '@/api/http';
import { apiFieldToPath } from '@/shared/components/MasterForm';

export interface SplitErrors {
  /** Errores de campo por ruta (`lines.2.quantity`, `supplier_invoice_number`...). */
  fields: Record<string, string>;
  /** Código y detalle del error general (sin campo), si lo hay. */
  general: { code: string; detail: string | undefined } | null;
}

/** Reparte un error de API en errores por campo/línea (`errors[].field`) y un error general. */
export function splitServerErrors(e: unknown, translate: (code: string, params?: Record<string, unknown>) => string): SplitErrors {
  if (!isApiError(e)) return { fields: {}, general: null };
  const fields: Record<string, string> = {};
  for (const fe of e.errors) fields[apiFieldToPath(fe.field)] = translate(fe.code, fe.params);
  return { fields, general: { code: e.code, detail: e.detail } };
}
