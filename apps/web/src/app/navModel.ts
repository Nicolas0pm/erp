import { CREATE_ACTIONS, NAV_GROUPS, NAV_ITEMS, type CreateAction, type NavGroupId, type NavItem } from './nav';
import { filterByPermission } from '@/shared/lib/permissions';

export interface NavSection {
  id: NavGroupId;
  labelKey: string;
  items: NavItem[];
}

/** Menú lateral filtrado por permisos; un grupo sin elementos permitidos no se muestra. */
export function buildNavigation(permissions: readonly string[]): NavSection[] {
  const allowed = filterByPermission(NAV_ITEMS, permissions);
  return NAV_GROUPS.map((g) => ({ ...g, items: allowed.filter((i) => i.group === g.id) })).filter((g) => g.items.length > 0);
}

export function allowedCreateActions(permissions: readonly string[]): CreateAction[] {
  return filterByPermission(CREATE_ACTIONS, permissions);
}

/**
 * ¿Está activo el enlace de navegación `to` (puede llevar query) para la ubicación actual?
 * Coincide por ruta (exacta o ancestro) y, si `to` trae parámetros, deben coincidir; `direction` ausente
 * equivale a `outbound` (pagos a proveedor), de modo que «Pagos» y «Cobros» no se activan a la vez.
 */
export function isNavActive(to: string, pathname: string, search: string): boolean {
  const u = new URL(to, 'http://x');
  if (u.pathname === '/') return pathname === '/';
  if (pathname !== u.pathname && !pathname.startsWith(`${u.pathname}/`)) return false;
  const cur = new URLSearchParams(search);
  for (const [k, v] of u.searchParams) {
    const actual = cur.get(k) ?? (k === 'direction' ? 'outbound' : null);
    if (actual !== v) return false;
  }
  return true;
}
