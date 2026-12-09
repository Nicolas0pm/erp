import type { ReactNode } from 'react';
import { usePermissions } from '@/shared/hooks/usePermissions';

export interface PermissionGateProps {
  perm: string | readonly string[];
  /** 'hide' (por defecto) oculta; un nodo se muestra en su lugar. */
  fallback?: 'hide' | ReactNode;
  children: ReactNode;
}

/** Cosmético: oculta o sustituye contenido sin permiso. La autoridad es el servidor. */
export function PermissionGate({ perm, fallback = 'hide', children }: PermissionGateProps) {
  const { can } = usePermissions();
  if (can(perm)) return <>{children}</>;
  return fallback === 'hide' ? null : <>{fallback}</>;
}
