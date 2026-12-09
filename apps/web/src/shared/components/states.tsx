import type { ReactNode } from 'react';
import { Alert, Button, CopyButton, Group, Skeleton, Stack, Text, ThemeIcon, Title } from '@mantine/core';
import { IconAlertTriangle, IconInbox, IconLock, IconSearchOff } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { isApiError } from '@/api/http';

export interface EmptyStateProps {
  title: string;
  description?: string;
  action?: ReactNode;
  variant?: 'empty' | 'filtered' | 'forbidden';
}

export function EmptyState({ title, description, action, variant = 'empty' }: EmptyStateProps) {
  const Icon = variant === 'filtered' ? IconSearchOff : variant === 'forbidden' ? IconLock : IconInbox;
  return (
    <Stack align="center" gap="sm" py="xl" role="status" data-testid="empty-state">
      <ThemeIcon variant="light" color="gray" size={48} radius="xl" aria-hidden>
        <Icon size={32} />
      </ThemeIcon>
      <Title order={3}>{title}</Title>
      {description && <Text c="dimmed" ta="center" maw={420}>{description}</Text>}
      {action}
    </Stack>
  );
}

export interface ErrorStateProps {
  error: unknown;
  onRetry?: () => void;
}

/** Fallo de carga: mensaje del Problem Details, request_id copiable y Reintentar (salvo 403). */
export function ErrorState({ error, onRetry }: ErrorStateProps) {
  const { t } = useTranslation();
  const api = isApiError(error) ? error : null;
  const forbidden = api?.status === 403;
  const notFound = api?.status === 404;
  const isServer = !api || api.status >= 500 || api.status === 0;

  let message: string;
  if (forbidden) message = t('errors.forbidden');
  else if (notFound) message = t('errors.notFound');
  else if (isServer) message = api?.code === 'NETWORK_ERROR' ? t('errors.network') : t('errors.generic');
  else message = api?.detail ?? t('errors.generic');

  return (
    <Alert
      role="alert"
      color="red"
      variant="light"
      icon={<IconAlertTriangle size={20} aria-hidden />}
      title={forbidden ? t('errors.forbiddenTitle') : t('errors.loadFailed')}
      data-testid="error-state"
    >
      <Stack gap="xs">
        <Text size="sm">{message}</Text>
        <Group gap="sm">
          {!forbidden && onRetry && (
            <Button size="xs" variant="default" onClick={onRetry}>
              {t('actions.retry')}
            </Button>
          )}
          {api?.requestId && (
            <CopyButton value={api.requestId}>
              {({ copied, copy }) => (
                <Button size="xs" variant="subtle" onClick={copy} aria-label={t('errors.copyRequestId')}>
                  {copied ? t('actions.copied') : `${t('errors.requestId')}: ${api.requestId}`}
                </Button>
              )}
            </CopyButton>
          )}
        </Group>
      </Stack>
    </Alert>
  );
}

export function TableSkeleton({ rows = 8, columns = 5 }: { rows?: number; columns?: number }) {
  const { t } = useTranslation();
  return (
    <div aria-busy="true" data-testid="table-skeleton">
      <span className="visually-hidden">{t('states.loading')}</span>
      <Stack gap={6}>
        {Array.from({ length: rows }, (_, r) => (
          <Group key={r} gap="md" wrap="nowrap">
            {Array.from({ length: columns }, (_, c) => (
              <Skeleton key={c} height={20} style={{ flex: c === 1 ? 3 : 1 }} />
            ))}
          </Group>
        ))}
      </Stack>
    </div>
  );
}

export function FormSkeleton({ fields = 6 }: { fields?: number }) {
  const { t } = useTranslation();
  return (
    <div aria-busy="true" data-testid="form-skeleton">
      <span className="visually-hidden">{t('states.loading')}</span>
      <Stack gap="md">
        <Skeleton height={28} width="40%" />
        {Array.from({ length: fields }, (_, i) => (
          <Skeleton key={i} height={34} />
        ))}
      </Stack>
    </div>
  );
}
