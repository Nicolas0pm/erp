/**
 * Capa HTTP única del frontend (docs/03-api.md §0, 02-arquitectura §6.5-6.6).
 * - Cookies de sesión (`credentials: 'include'`) y cabecera CSRF en métodos que mutan.
 * - Errores Problem Details (RFC 9457) como `ApiError`.
 * - 401 de sesión -> manejador registrado por la app (redirige a /login).
 * - Seguimiento de actividad y de peticiones lentas (ServerWakeBanner).
 * `orvalMutator` es el mutator que usará el cliente generado.
 */
export const API_BASE: string = import.meta.env.VITE_API_URL ?? '/api/v1';

export interface ProblemFieldError {
  field: string;
  code: string;
  params?: Record<string, unknown>;
}

export interface ProblemDetails {
  type?: string;
  title?: string;
  status?: number;
  code?: string;
  detail?: string;
  request_id?: string;
  errors?: ProblemFieldError[];
  /** Códigos extra del error (p. ej. permisos que faltan en CANNOT_GRANT). */
  codes?: string[];
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: string | undefined;
  readonly requestId: string | undefined;
  readonly errors: ProblemFieldError[];
  readonly codes: string[];
  readonly retryAfter: number | undefined;

  constructor(status: number, problem: ProblemDetails, retryAfter?: number) {
    super(problem.detail ?? problem.title ?? `HTTP ${status}`);
    this.name = 'ApiError';
    this.status = status;
    this.code = problem.code ?? defaultCode(status);
    this.detail = problem.detail;
    this.requestId = problem.request_id;
    this.errors = problem.errors ?? [];
    this.codes = problem.codes ?? [];
    this.retryAfter = retryAfter;
  }
}

function defaultCode(status: number): string {
  if (status === 0) return 'NETWORK_ERROR';
  if (status === 401) return 'NOT_AUTHENTICATED';
  if (status === 403) return 'PERMISSION_DENIED';
  if (status === 404) return 'NOT_FOUND';
  if (status >= 500) return 'INTERNAL_ERROR';
  return 'BAD_REQUEST';
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}

// ---------- Estado de red observable (ServerWakeBanner, banner offline) ----------
export interface NetState {
  slow: boolean;
}
let netState: NetState = { slow: false };
let slowPending = 0;
const netListeners = new Set<() => void>();
function setNet(next: NetState) {
  if (next.slow === netState.slow) return;
  netState = next;
  netListeners.forEach((l) => l());
}
export const netStore = {
  subscribe(l: () => void) {
    netListeners.add(l);
    return () => netListeners.delete(l);
  },
  getSnapshot: () => netState,
};
export const SLOW_REQUEST_MS = 3000;

// ---------- Actividad (sesión por inactividad) ----------
let lastActivity = Date.now();
export const getLastActivity = () => lastActivity;
export const touchActivity = () => {
  lastActivity = Date.now();
};

// ---------- 401 ----------
type UnauthorizedHandler = (err: ApiError) => void;
let onUnauthorized: UnauthorizedHandler | null = null;
export function setUnauthorizedHandler(h: UnauthorizedHandler | null) {
  onUnauthorized = h;
}

const PUBLIC_PATHS = ['/auth/login', '/auth/demo', '/auth/password/forgot', '/auth/password/reset'];

export function readCsrfToken(): string | null {
  const m = /(?:^|;\s*)erp_csrf=([^;]+)/.exec(document.cookie);
  return m?.[1] ? decodeURIComponent(m[1]) : null;
}

export type QueryValue = string | number | boolean | null | undefined | readonly (string | number | boolean)[];

export function buildQuery(params?: Record<string, QueryValue>): string {
  if (!params) return '';
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue;
    if (Array.isArray(v)) v.forEach((x) => sp.append(k, String(x)));
    else sp.append(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : '';
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  query?: Record<string, QueryValue>;
  body?: unknown;
  formData?: FormData;
  signal?: AbortSignal;
}

export async function apiFetch<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const method = opts.method ?? 'GET';
  const headers: Record<string, string> = { Accept: 'application/json, application/problem+json' };
  let body: BodyInit | undefined;
  if (opts.formData) body = opts.formData;
  else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(opts.body);
  }
  if (method !== 'GET') {
    const csrf = readCsrfToken();
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }

  let slowMarked = false;
  const timer = setTimeout(() => {
    slowMarked = true;
    slowPending += 1;
    setNet({ slow: true });
  }, SLOW_REQUEST_MS);
  const done = () => {
    clearTimeout(timer);
    if (slowMarked) slowPending -= 1;
    if (slowPending <= 0) setNet({ slow: false });
  };

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}${buildQuery(opts.query)}`, {
      method,
      headers,
      body,
      credentials: 'include',
      signal: opts.signal,
    });
  } catch (e) {
    done();
    if (e instanceof DOMException && e.name === 'AbortError') throw e;
    throw new ApiError(0, { code: 'NETWORK_ERROR', detail: 'No se pudo conectar con el servidor' });
  }
  done();
  touchActivity();

  if (res.ok) {
    if (res.status === 204 || (res.status === 202 && res.headers.get("content-length") === "0")) return undefined as T;
    const text = await res.text();
    return (text ? JSON.parse(text) : undefined) as T;
  }

  let problem: ProblemDetails = {};
  try {
    problem = (await res.json()) as ProblemDetails;
  } catch {
    problem = {};
  }
  const retry = Number(res.headers.get('Retry-After'));
  const err = new ApiError(res.status, problem, Number.isFinite(retry) && retry > 0 ? retry : undefined);
  if (res.status === 401 && !PUBLIC_PATHS.includes(path)) onUnauthorized?.(err);
  throw err;
}

/** Mutator para el cliente generado por Orval. */
export async function orvalMutator<T>(config: {
  url: string;
  method: string;
  params?: object;
  data?: unknown;
  headers?: Record<string, string>;
  responseType?: string;
  signal?: AbortSignal;
}): Promise<T> {
  const url = config.url.replace(/^\/api\/v1/, '');
  return apiFetch<T>(url, {
    method: config.method.toUpperCase() as RequestOptions['method'],
    query: config.params as Record<string, QueryValue> | undefined,
    body: config.data instanceof FormData ? undefined : config.data,
    formData: config.data instanceof FormData ? config.data : undefined,
    signal: config.signal,
  });
}

/** URL absoluta (relativa al origen) para descargas directas, p. ej. exportar CSV. */
export function downloadUrl(path: string, query?: Record<string, QueryValue>): string {
  return `${API_BASE}${path}${buildQuery(query)}`;
}
