/** Cálculo de la caducidad por inactividad (RC-16, I-16). Puro y testeable. */
export interface IdleInput {
  idleExpiresAt: string;
  idleTimeoutMinutes: number;
  lastActivityMs: number;
}

/**
 * La API devuelve `idle_expires_at` en /auth/me, pero cada petición posterior lo desplaza.
 * Se toma el mayor entre ese valor y la última actividad + idle_timeout.
 */
export function idleExpiryMs({ idleExpiresAt, idleTimeoutMinutes, lastActivityMs }: IdleInput): number {
  const fromServer = Date.parse(idleExpiresAt);
  const fromActivity = lastActivityMs + idleTimeoutMinutes * 60_000;
  return Math.max(Number.isNaN(fromServer) ? 0 : fromServer, fromActivity);
}

export function remainingSeconds(expiryMs: number, nowMs: number): number {
  return Math.max(0, Math.ceil((expiryMs - nowMs) / 1000));
}

export function formatCountdown(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

/** Solo rutas internas como destino tras el login (evita open redirect). */
export function safeNext(next: string | null | undefined): string {
  if (!next || !next.startsWith('/') || next.startsWith('//') || next.startsWith('/\\')) return '/';
  return next;
}
