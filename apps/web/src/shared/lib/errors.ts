import type { TFunction } from 'i18next';
import { isApiError } from '@/api/http';

/** Texto en español para un error de API: traduce por `code` y, si no existe, usa el `detail` del servidor. */
export function errorMessage(t: TFunction, e: unknown): string {
  if (isApiError(e)) {
    if (e.code === 'NETWORK_ERROR') return t('errors.network');
    const base = t(`errors.codes.${e.code}`, { defaultValue: e.detail ?? t('errors.generic'), ...paramsOf(e) });
    return e.codes.length > 0 ? `${base}: ${e.codes.join(', ')}` : base;
  }
  return t('errors.generic');
}

function paramsOf(e: { errors: { params?: Record<string, unknown> }[] }): Record<string, unknown> {
  return e.errors[0]?.params ?? {};
}
