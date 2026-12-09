import { StatusBadge } from '@/shared/components/StatusBadge';
import { isKnownStatus, toStatusCode } from './docStatus';

/** Insignia de un estado de documento recibido de la API (desconocido: muestra el texto tal cual). */
export function DocStatusBadge({ status, label }: { status: string; label?: string }) {
  return <StatusBadge code={toStatusCode(status)} label={label ?? (isKnownStatus(status) ? undefined : status)} />;
}
