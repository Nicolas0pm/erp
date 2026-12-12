/** Lógica pura de permisos (código `<módulo>.<recurso>.<acción>`). La autoridad real es el servidor. */
export function hasPermission(granted: readonly string[], required: string | readonly string[] | undefined): boolean {
  if (required === undefined) return true;
  const set = new Set(granted);
  const list = typeof required === 'string' ? [required] : required;
  return list.length === 0 ? true : list.some((p) => set.has(p));
}

/** Acciones de solo lectura (consulta y exportación). El resto (create, edit, approve, cancel...) escribe. */
const READ_ACTIONS = new Set(['view', 'view_cost', 'export']);
export function isReadPermission(code: string): boolean {
  return READ_ACTIONS.has(code.split('.').pop() ?? '');
}

export function hasAllPermissions(granted: readonly string[], required: readonly string[]): boolean {
  const set = new Set(granted);
  return required.every((p) => set.has(p));
}

export interface PermissionGated {
  /** Basta con uno de ellos. Sin definir: visible con sesión. */
  permission?: string | readonly string[];
}

export function filterByPermission<T extends PermissionGated>(items: readonly T[], granted: readonly string[]): T[] {
  return items.filter((i) => hasPermission(granted, i.permission));
}

export const PERMISSION_ACTIONS = ['view', 'create', 'edit', 'approve', 'cancel', 'export'] as const;
export type PermissionAction = (typeof PERMISSION_ACTIONS)[number];
