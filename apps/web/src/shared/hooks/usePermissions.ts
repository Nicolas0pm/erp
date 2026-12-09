import { useMemo } from 'react';
import { useSession } from '@/app/session-context';
import { hasPermission } from '@/shared/lib/permissions';

export interface Permissions {
  permissions: readonly string[];
  /** true si tiene el permiso (o alguno de la lista). */
  can: (code: string | readonly string[] | undefined) => boolean;
}

export function usePermissions(): Permissions {
  const { me } = useSession();
  return useMemo(
    () => ({ permissions: me.permissions, can: (code) => hasPermission(me.permissions, code) }),
    [me.permissions],
  );
}
