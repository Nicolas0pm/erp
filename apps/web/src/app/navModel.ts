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
