import type { ReactNode } from 'react';
import { Anchor, Breadcrumbs, Group, Stack, Text, Title } from '@mantine/core';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';

export interface Crumb {
  label: string;
  to?: string;
}

export interface PageHeaderProps {
  title: ReactNode;
  description?: ReactNode;
  breadcrumbs?: Crumb[];
  /** Insignias junto al título. */
  badges?: ReactNode;
  /** Acciones de página (máx. 1 primaria + menú). */
  actions?: ReactNode;
}

/** Migas + único h1 + acciones de página. */
export function PageHeader({ title, description, breadcrumbs, badges, actions }: PageHeaderProps) {
  const { t } = useTranslation();
  return (
    <Stack gap={4} mb="md">
      {breadcrumbs && breadcrumbs.length > 0 && (
        <Breadcrumbs aria-label={t('nav.breadcrumbs')} separatorMargin={6}>
          {breadcrumbs.map((c) =>
            c.to ? (
              <Anchor key={c.label} component={Link} to={c.to} size="sm">
                {c.label}
              </Anchor>
            ) : (
              <Text key={c.label} size="sm" c="dimmed">
                {c.label}
              </Text>
            ),
          )}
        </Breadcrumbs>
      )}
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
        <Stack gap={2} style={{ minWidth: 0 }}>
          <Group gap="sm" align="center">
            <Title order={1}>{title}</Title>
            {badges}
          </Group>
          {description && <Text c="dimmed" size="sm">{description}</Text>}
        </Stack>
        {actions && <Group gap="sm">{actions}</Group>}
      </Group>
    </Stack>
  );
}
