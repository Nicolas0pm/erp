import { describe, expect, it } from 'vitest';
import { filterByPermission, hasAllPermissions, hasPermission } from './permissions';
import { buildNavigation, allowedCreateActions } from '@/app/navModel';

describe('hasPermission', () => {
  const granted = ['sales.invoice.view', 'masterdata.customer.view'];
  it('sin requisito, siempre se permite', () => {
    expect(hasPermission(granted, undefined)).toBe(true);
    expect(hasPermission([], [])).toBe(true);
  });
  it('un código concreto', () => {
    expect(hasPermission(granted, 'sales.invoice.view')).toBe(true);
    expect(hasPermission(granted, 'sales.invoice.approve')).toBe(false);
  });
  it('una lista exige al menos uno', () => {
    expect(hasPermission(granted, ['x.y.z', 'masterdata.customer.view'])).toBe(true);
    expect(hasPermission(granted, ['x.y.z', 'a.b.c'])).toBe(false);
  });
  it('hasAllPermissions exige todos', () => {
    expect(hasAllPermissions(granted, ['sales.invoice.view', 'masterdata.customer.view'])).toBe(true);
    expect(hasAllPermissions(granted, ['sales.invoice.view', 'a.b.c'])).toBe(false);
  });
  it('filterByPermission conserva los elementos sin permiso requerido', () => {
    const items = [{ id: 1 }, { id: 2, permission: 'a.b.c' }, { id: 3, permission: 'sales.invoice.view' }];
    expect(filterByPermission(items, granted).map((i) => i.id)).toEqual([1, 3]);
  });
});

describe('menú lateral por permisos', () => {
  it('sin permisos solo queda el dashboard y el grupo vacío desaparece', () => {
    const nav = buildNavigation([]);
    expect(nav.map((g) => g.id)).toEqual(['home']);
    expect(nav[0]?.items.map((i) => i.id)).toEqual(['dashboard']);
  });
  it('muestra solo los grupos y elementos permitidos', () => {
    const nav = buildNavigation(['masterdata.customer.view', 'core.user.view']);
    expect(nav.map((g) => g.id)).toEqual(['home', 'masters', 'settings']);
    expect(nav.find((g) => g.id === 'masters')?.items.map((i) => i.id)).toEqual(['customers']);
    expect(nav.find((g) => g.id === 'settings')?.items.map((i) => i.id)).toEqual(['users']);
  });
  it('las acciones de crear exigen el permiso create', () => {
    expect(allowedCreateActions(['masterdata.customer.view'])).toHaveLength(0);
    expect(allowedCreateActions(['masterdata.customer.create']).map((a) => a.id)).toEqual(['new-customer']);
  });
});
