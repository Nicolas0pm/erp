import type { PermissionOut } from '@/api/types';
import { PERMISSION_ACTIONS } from '@/shared/lib/permissions';

export interface MatrixResource {
  module: string;
  resource: string;
  /** acción -> permiso del catálogo (solo las que existen para el recurso). */
  actions: Record<string, PermissionOut>;
  /** Acciones fuera de las 6 estándar (p. ej. view_cost). */
  extras: PermissionOut[];
}
export interface MatrixModule {
  module: string;
  resources: MatrixResource[];
}

const STANDARD = new Set<string>(PERMISSION_ACTIONS);

/** Agrupa el catálogo en módulo -> recurso -> acción (matriz de 6 columnas + extras). */
export function buildMatrix(catalog: readonly PermissionOut[]): MatrixModule[] {
  const modules = new Map<string, Map<string, MatrixResource>>();
  for (const p of catalog) {
    const mod = modules.get(p.module) ?? new Map<string, MatrixResource>();
    modules.set(p.module, mod);
    const res = mod.get(p.resource) ?? { module: p.module, resource: p.resource, actions: {}, extras: [] };
    mod.set(p.resource, res);
    if (STANDARD.has(p.action)) res.actions[p.action] = p;
    else res.extras.push(p);
  }
  return [...modules.entries()].map(([module, rs]) => ({ module, resources: [...rs.values()] }));
}

export function resourceCodes(r: MatrixResource): string[] {
  return [...Object.values(r.actions), ...r.extras].map((p) => p.code);
}

/**
 * Cambia un permiso respetando dependencias: conceder cualquier acción concede Ver;
 * quitar Ver quita todas las demás del recurso.
 */
export function togglePermission(selected: readonly string[], resource: MatrixResource, perm: PermissionOut, on: boolean): string[] {
  const set = new Set(selected);
  const view = resource.actions['view'];
  if (on) {
    set.add(perm.code);
    if (view) set.add(view.code);
  } else if (view && perm.code === view.code) {
    for (const c of resourceCodes(resource)) set.delete(c);
  } else {
    set.delete(perm.code);
  }
  return [...set];
}

/** Activa o desactiva un grupo de permisos (fila, columna o módulo), respetando la dependencia de Ver. */
export function setGroup(selected: readonly string[], resources: readonly MatrixResource[], perms: readonly PermissionOut[], on: boolean): string[] {
  let current = [...selected];
  for (const perm of perms) {
    const res = resources.find((r) => r.module === perm.module && r.resource === perm.resource);
    if (res) current = togglePermission(current, res, perm, on);
  }
  return current;
}

export type CheckState = 'all' | 'none' | 'some';
export function groupState(selected: readonly string[], perms: readonly PermissionOut[]): CheckState {
  if (perms.length === 0) return 'none';
  const set = new Set(selected);
  const n = perms.filter((p) => set.has(p.code)).length;
  return n === 0 ? 'none' : n === perms.length ? 'all' : 'some';
}

export function diffPermissions(before: readonly string[], after: readonly string[]): { added: string[]; removed: string[] } {
  const b = new Set(before);
  const a = new Set(after);
  return { added: after.filter((c) => !b.has(c)), removed: before.filter((c) => !a.has(c)) };
}
