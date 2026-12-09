import { ActionIcon, Group, Paper, Skeleton, Stack, Text, Tooltip, UnstyledButton } from '@mantine/core';
import { IconAlertTriangle, IconInfoCircle } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';

export interface KpiCardProps {
  label: string;
  /** Valor ya formateado. */
  value?: string;
  hint?: string;
  /** Definición (tooltip). */
  definition?: string;
  link?: string;
  updatedAt?: string;
  loading?: boolean;
  error?: boolean;
  onRetry?: () => void;
}

/** Tarjeta de KPI con estados de carga, error y sin datos. */
export function KpiCard({ label, value, hint, definition, link, updatedAt, loading, error, onRetry }: KpiCardProps) {
  const { t } = useTranslation();
  const body = (
    <Stack gap={4}>
      <Group justify="space-between" wrap="nowrap" gap="xs">
        <Text size="sm" fw={500} c="dimmed" component="h2" m={0}>
          {label}
        </Text>
        {definition && (
          <Tooltip label={definition} multiline w={240}>
            <ActionIcon size="sm" aria-label={definition}>
              <IconInfoCircle size={16} aria-hidden />
            </ActionIcon>
          </Tooltip>
        )}
      </Group>
      {loading ? (
        <Skeleton height={32} width="60%" data-testid="kpi-skeleton" />
      ) : error ? (
        <Group gap={6}>
          <IconAlertTriangle size={18} color="var(--erp-warning)" aria-hidden />
          <Text fw={500}>{t('states.unavailable')}</Text>
          {onRetry && (
            <UnstyledButton onClick={onRetry} c="var(--erp-link)" fz="sm" style={{ textDecoration: 'underline' }}>
              {t('actions.retry')}
            </UnstyledButton>
          )}
        </Group>
      ) : (
        <Text fz="var(--erp-fs-3xl)" fw={600} lh={1.15} className="erp-num" style={{ textAlign: 'left' }}>
          {value ?? '—'}
        </Text>
      )}
      {hint && !loading && <Text size="xs" c="dimmed">{hint}</Text>}
      {updatedAt && !loading && !error && <Text size="xs" c="dimmed">{t('states.updatedAt', { time: updatedAt })}</Text>}
    </Stack>
  );
  const card = <Paper p="md">{body}</Paper>;
  return link && !error && !loading ? (
    <Link to={link} style={{ display: 'block', color: 'inherit', textDecoration: 'none' }}>
      {card}
    </Link>
  ) : (
    card
  );
}
