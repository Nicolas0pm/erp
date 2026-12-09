import { describe, expect, it } from 'vitest';
import type { PermissionOut } from '@/api/types';
import { buildMatrix, diffPermissions, groupState, setGroup, togglePermission } from './permissionMatrix';

const p = (module: string, resource: string, action: string): PermissionOut => ({ module, resource, action, code: `${module}.${resource}.${action}`, label_key: '' });
const catalog = [
  p('sales', 'invoice', 'view'), p('sales', 'invoice', 'create'), p('sales', 'invoice', 'approve'),
  p('sales', 'quote', 'view'), p('sales', 'quote', 'edit'),
  p('masterdata', 'product', 'view'), p('masterdata', 'product', 'view_cost'),
];

describe('matriz de permisos', () => {
  const matrix = buildMatrix(catalog);
  const invoice = matrix.find((m) => m.module === 'sales')?.resources.find((r) => r.resource === 'invoice');
  const product = matrix.find((m) => m.module === 'masterdata')?.resources[0];

  it('agrupa por módulo y recurso y separa las acciones extra', () => {
    expect(matrix.map((m) => m.module)).toEqual(['sales', 'masterdata']);
    expect(Object.keys(invoice?.actions ?? {})).toEqual(['view', 'create', 'approve']);
    expect(product?.extras.map((e) => e.action)).toEqual(['view_cost']);
  });
  it('conceder una acción concede Ver', () => {
    const res = togglePermission([], invoice!, invoice!.actions['approve']!, true);
    expect(res.sort()).toEqual(['sales.invoice.approve', 'sales.invoice.view']);
  });
  it('quitar Ver quita el resto del recurso', () => {
    const res = togglePermission(['sales.invoice.view', 'sales.invoice.create', 'sales.quote.view'], invoice!, invoice!.actions['view']!, false);
    expect(res).toEqual(['sales.quote.view']);
  });
  it('quitar una acción no afecta a Ver', () => {
    const res = togglePermission(['sales.invoice.view', 'sales.invoice.create'], invoice!, invoice!.actions['create']!, false);
    expect(res).toEqual(['sales.invoice.view']);
  });
  it('setGroup activa una columna entera respetando Ver', () => {
    const edit = catalog.filter((c) => c.action === 'edit');
    const all = matrix.flatMap((m) => m.resources);
    expect(setGroup([], all, edit, true).sort()).toEqual(['sales.quote.edit', 'sales.quote.view']);
  });
  it('groupState distingue todo, nada y parcial', () => {
    const inv = Object.values(invoice!.actions);
    expect(groupState([], inv)).toBe('none');
    expect(groupState(['sales.invoice.view'], inv)).toBe('some');
    expect(groupState(inv.map((x) => x.code), inv)).toBe('all');
  });
  it('diffPermissions cuenta altas y bajas', () => {
    expect(diffPermissions(['a', 'b'], ['b', 'c'])).toEqual({ added: ['c'], removed: ['a'] });
  });
});
