import type { ReactNode } from 'react';
import { ActionIcon, Group, Paper, Stack, Text, Title, useComputedColorScheme, useMantineColorScheme } from '@mantine/core';
import { IconMoon, IconSun } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { ServerWakeBanner } from '@/shared/components/Banners';

export function AuthLayout({ title, children }: { title: string; children: ReactNode }) {
  const { t } = useTranslation('auth');
  const { setColorScheme } = useMantineColorScheme();
  const scheme = useComputedColorScheme('light');
  return (
    <>
      <div className="erp-auth-page">
        <Group justify="flex-end" style={{ position: 'fixed', top: 12, right: 16 }}>
          <ActionIcon aria-label={scheme === 'dark' ? t('common:header.lightMode') : t('common:header.darkMode')} onClick={() => setColorScheme(scheme === 'dark' ? 'light' : 'dark')}>
            {scheme === 'dark' ? <IconSun size={20} /> : <IconMoon size={20} />}
          </ActionIcon>
        </Group>
        <main className="erp-auth-card">
          <Paper p="xl">
            <Stack gap="md">
              <Text fw={700} c="var(--erp-primary)" fz="lg">ERP · {t('tagline')}</Text>
              <Title order={1}>{title}</Title>
              {children}
            </Stack>
          </Paper>
        </main>
      </div>
      <div style={{ position: 'fixed', bottom: 0, left: 0, right: 0 }}>
        <ServerWakeBanner />
      </div>
    </>
  );
}
