import type { StatusCode } from '@/shared/components/StatusBadge';
import { statusTokens } from '@/shared/components/StatusBadge';

/** Estado de la API -> insignia. Estados desconocidos caen en "draft" sin romper la pantalla. */
export function toStatusCode(status: string | null | undefined): StatusCode {
  if (status && status in statusTokens) return status as StatusCode;
  return 'draft';
}

export const isKnownStatus = (status: string | null | undefined): boolean => !!status && status in statusTokens;
