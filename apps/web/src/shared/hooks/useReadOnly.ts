import { useSession } from '@/app/session-context';

/**
 * true en la sesión demo: toda acción de escritura debe ocultarse o quedar en solo lectura,
 * aunque el usuario tuviera el permiso. `usePermissions().can` ya lo aplica; este hook cubre el resto de casos.
 */
export function useReadOnly(): boolean {
  return useSession().me.is_demo;
}
