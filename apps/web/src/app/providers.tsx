import { useEffect, useState, type ReactNode } from 'react';
import { MantineProvider } from '@mantine/core';
import { DatesProvider } from '@mantine/dates';
import { Notifications } from '@mantine/notifications';
import { QueryClientProvider } from '@tanstack/react-query';
import { I18nextProvider } from 'react-i18next';
import { setUnauthorizedHandler } from '@/api/http';
import i18n from '@/i18n';
import { ConfirmProvider } from '@/shared/components/ConfirmDialog';
import { createQueryClient } from './queryClient';
import { expireSession } from './session';
import { useApplyDensity } from './preferences';
import { cssVariablesResolver, theme } from './theme';

function Effects() {
  useApplyDensity();
  return null;
}

export function AppProviders({ children }: { children: ReactNode }) {
  const [qc] = useState(createQueryClient);
  useEffect(() => {
    setUnauthorizedHandler(() => expireSession(qc));
    return () => setUnauthorizedHandler(null);
  }, [qc]);
  return (
    <I18nextProvider i18n={i18n}>
      <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} defaultColorScheme="auto">
        <DatesProvider settings={{ locale: 'es', firstDayOfWeek: 1 }}>
          <QueryClientProvider client={qc}>
            <ConfirmProvider>
              <Notifications position="top-right" zIndex={500} autoClose={4000} />
              <Effects />
              {children}
            </ConfirmProvider>
          </QueryClientProvider>
        </DatesProvider>
      </MantineProvider>
    </I18nextProvider>
  );
}
