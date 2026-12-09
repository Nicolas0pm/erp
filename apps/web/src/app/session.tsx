import { useCallback, useMemo, type ReactNode } from 'react';
import { Center, Loader, Stack } from '@mantine/core';
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { Navigate, useLocation, useNavigate } from 'react-router';
import { useTranslation } from 'react-i18next';
import { authApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import type { MeOut } from '@/api/types';
import { ErrorState } from '@/shared/components/states';
import { ServerWakeBanner } from '@/shared/components/Banners';
import { SessionContext, type SessionValue } from './session-context';

export const ME_KEY = ['me'] as const;

let sessionExpired = false;
export const wasSessionExpired = () => sessionExpired;
export const clearSessionExpired = () => {
  sessionExpired = false;
};

/** Sesión caducada o invalidada: vacía la caché y deja que el guard redirija a /login. */
export function expireSession(qc: QueryClient) {
  sessionExpired = true;
  qc.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] });
  qc.setQueryData(ME_KEY, null);
}

async function fetchMe(signal?: AbortSignal): Promise<MeOut | null> {
  try {
    return await authApi.me(signal);
  } catch (e) {
    if (isApiError(e) && e.status === 401) return null;
    throw e;
  }
}

export function useMeQuery() {
  return useQuery({ queryKey: ME_KEY, queryFn: ({ signal }) => fetchMe(signal), staleTime: Infinity, retry: 1 });
}

/** Guard de sesión: carga /auth/me, redirige a /login?next= si no hay sesión y expone el contexto. */
export function SessionProvider({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const q = useMeQuery();

  const refresh = useCallback(async () => {
    await qc.invalidateQueries({ queryKey: ME_KEY });
  }, [qc]);
  const logout = useCallback(async () => {
    try {
      await authApi.logout();
    } finally {
      qc.clear();
      void navigate('/login', { replace: true });
    }
  }, [qc, navigate]);
  const switchCompany = useCallback(
    async (companyId: string) => {
      const me = await authApi.switchCompany(companyId);
      qc.removeQueries({ predicate: (query) => query.queryKey[0] !== ME_KEY[0] });
      qc.setQueryData(ME_KEY, me);
      void navigate('/');
    },
    [qc, navigate],
  );

  const me = q.data ?? null;
  const value = useMemo<SessionValue | null>(() => (me ? { me, refresh, logout, switchCompany } : null), [me, refresh, logout, switchCompany]);

  if (q.isLoading) {
    return (
      <Center mih="100vh" role="status">
        <Stack align="center">
          <Loader />
          <span className="visually-hidden">{t('states.loading')}</span>
          <ServerWakeBanner />
        </Stack>
      </Center>
    );
  }
  if (q.isError) {
    return (
      <Center mih="100vh" p="md">
        <Stack maw={520} w="100%">
          <ServerWakeBanner />
          <ErrorState error={q.error} onRetry={() => void q.refetch()} />
        </Stack>
      </Center>
    );
  }
  if (!value) {
    const next = location.pathname + location.search;
    const params = new URLSearchParams();
    if (next !== '/') params.set('next', next);
    if (sessionExpired) params.set('expired', '1');
    const qs = params.toString();
    return <Navigate to={`/login${qs ? `?${qs}` : ''}`} replace />;
  }
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
