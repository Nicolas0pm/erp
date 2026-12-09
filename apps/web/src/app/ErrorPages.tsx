import { Button } from '@mantine/core';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { EmptyState } from '@/shared/components/states';
import { usePermissions } from '@/shared/hooks/usePermissions';
import type { ReactNode } from 'react';

export function ForbiddenPage() {
  const { t } = useTranslation();
  return (
    <EmptyState variant="forbidden" title={t('errors.forbiddenTitle')} description={t('errors.forbidden')} action={<Button component={Link} to="/">{t('errors.goHome')}</Button>} />
  );
}

export function NotFoundPage() {
  const { t } = useTranslation();
  return <EmptyState variant="filtered" title={t('errors.notFoundTitle')} description={t('errors.notFound')} action={<Button component={Link} to="/">{t('errors.goHome')}</Button>} />;
}

/** Guard por ruta: sin permiso -> pantalla 403 (cosmético; el servidor decide). */
export function PermissionRoute({ perm, children }: { perm: string | readonly string[]; children: ReactNode }) {
  const { can } = usePermissions();
  return can(perm) ? <>{children}</> : <ForbiddenPage />;
}
