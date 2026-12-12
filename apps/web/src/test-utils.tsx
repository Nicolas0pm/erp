import type { ReactElement } from 'react';
import { MantineProvider } from '@mantine/core';
import { DatesProvider } from '@mantine/dates';
import { render } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { I18nextProvider } from 'react-i18next';
import { createMemoryRouter, RouterProvider, useLocation } from 'react-router';
import { SessionContext, type SessionMe } from '@/app/session-context';
import { theme } from '@/app/theme';
import i18n from '@/i18n';
import { ConfirmProvider } from '@/shared/components/ConfirmDialog';

export function makeMe(permissions: string[] = [], demo = false): SessionMe {
  return {
    is_demo: demo,
    user: { id: 'u1', email: 'nico@example.test', name: 'Nico', locale: 'es' },
    active_company: { id: 'c1', name: 'Empresa Demo', base_currency: 'EUR', locale: 'es-ES', timezone: 'Europe/Madrid', date_format: 'dd/mm/yyyy', logo_url: null },
    companies: [{ id: 'c1', name: 'Empresa Demo' }],
    permissions,
    session: { idle_timeout_minutes: 30, idle_expires_at: new Date(Date.now() + 30 * 60_000).toISOString(), expires_at: new Date(Date.now() + 12 * 3600_000).toISOString() },
  };
}

export function LocationProbe() {
  const l = useLocation();
  return <div data-testid="location">{l.pathname + l.search}</div>;
}

export interface RenderOptions {
  permissions?: string[];
  route?: string;
  /** Sesión demo (`is_demo: true`): solo lectura. */
  demo?: boolean;
  logout?: () => Promise<void>;
}

/** Renderiza con Mantine, i18n, TanStack Query, router de datos y una sesión simulada. */
export function renderApp(ui: ReactElement, { permissions = [], route = '/', demo = false, logout = async () => undefined }: RenderOptions = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  const router = createMemoryRouter(
    [{ path: '*', element: <><LocationProbe />{ui}</> }],
    { initialEntries: [route] },
  );
  const me = makeMe(permissions, demo);
  const result = render(
    <I18nextProvider i18n={i18n}>
      <MantineProvider theme={theme} env="test">
        <DatesProvider settings={{ locale: 'es' }}>
          <QueryClientProvider client={qc}>
            <SessionContext.Provider value={{ me, refresh: async () => undefined, logout, switchCompany: async () => undefined }}>
              <ConfirmProvider>
                <RouterProvider router={router} />
              </ConfirmProvider>
            </SessionContext.Provider>
          </QueryClientProvider>
        </DatesProvider>
      </MantineProvider>
    </I18nextProvider>,
  );
  return { ...result, router, qc };
}
