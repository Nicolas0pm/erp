import { useMemo } from 'react';
import { useSession } from '@/app/session-context';
import { hasPermission, isReadPermission } from '@/shared/lib/permissions';

export interface Permissions {
  /** Permisos efectivos: en sesión demo solo los de lectura y exportación. */
  permissions: readonly string[];
  /** true si tiene el permiso (o alguno de la lista). Siempre false para escrituras en modo demo. */
  can: (code: string | readonly string[] | undefined) => boolean;
  readOnly: boolean;
}

export function usePermissions(): Permissions {
  const { me } = useSession();
  const readOnly = me.is_demo;
  return useMemo(() => {
    const permissions = readOnly ? me.permissions.filter(isReadPermission) : me.permissions;
    return { permissions, readOnly, can: (code) => hasPermission(permissions, code) };
  }, [me.permissions, readOnly]);
}
