import { Anchor, Button, Group, Text } from '@mantine/core';
import { IconEye } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';

/** Franja fija del modo demo: avisa de que es solo lectura con datos ficticios y permite salir. */
export function DemoBanner({ height, onExit }: { height: number; onExit: () => void }) {
  const { t } = useTranslation();
  return (
    <Group
      role="region"
      aria-label={t('header.demoBanner')}
      data-testid="demo-banner"
      h={height}
      px="md"
      gap="sm"
      wrap="nowrap"
      justify="center"
      style={{ background: 'var(--mantine-color-yellow-light)', borderBottom: '1px solid var(--erp-border)' }}
    >
      <IconEye size={18} aria-hidden style={{ flexShrink: 0 }} />
      <Text size="sm" fw={600} truncate>{t('header.demoBanner')}</Text>
      <Anchor component="button" type="button" size="sm" onClick={onExit} visibleFrom="sm">{t('header.demoLogin')}</Anchor>
      <Button size="compact-sm" variant="default" onClick={onExit} style={{ flexShrink: 0 }}>{t('header.demoExit')}</Button>
    </Group>
  );
}
