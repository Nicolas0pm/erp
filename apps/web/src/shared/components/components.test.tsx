import { describe, expect, it, vi } from 'vitest';
import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { z } from 'zod';
import { ApiError } from '@/api/http';
import type { Page } from '@/api/types';
import { renderApp } from '@/test-utils';
import { ConfirmDialog, useConfirm } from './ConfirmDialog';
import { ConflictDialog } from './ConflictDialog';
import { DataTable, type DataTableColumn } from './DataTable';
import { computePreset, DateField } from './DateFields';
import { DecimalInput, MoneyInput, QuantityInput } from './DecimalInputs';
import { TextField } from './fields';
import { MasterForm } from './MasterForm';
import { PermissionGate } from './PermissionGate';
import { StatusBadge } from './StatusBadge';
import { EmptyState, ErrorState } from './states';
import { dayjs } from '@/shared/lib/dates';

interface Row { id: string; name: string }
const columns: DataTableColumn<Row>[] = [
  { id: 'name', header: 'Nombre', meta: { sortKey: 'name' }, cell: ({ row }) => row.original.name },
];
const page = (items: Row[], total = items.length, p = 1): Page<Row> => ({ items, total, page: p, page_size: 25 });

describe('DataTable', () => {
  it('muestra el estado de carga y luego las filas', async () => {
    const fetcher = vi.fn().mockResolvedValue(page([{ id: '1', name: 'Alfa' }, { id: '2', name: 'Beta' }]));
    renderApp(<DataTable<Row> queryKey="t1" caption="Cosas" columns={columns} fetcher={fetcher} />);
    expect(screen.getByTestId('table-skeleton')).toBeInTheDocument();
    expect(await screen.findByText('Alfa')).toBeInTheDocument();
    expect(screen.getByText('Mostrando 1 a 2 de 2')).toBeInTheDocument();
    expect(fetcher.mock.calls[0]?.[0]).toMatchObject({ page: 1, page_size: 25 });
  });

  it('estado vacío sin filtros y con filtros', async () => {
    const fetcher = vi.fn().mockResolvedValue(page([]));
    renderApp(<DataTable<Row> queryKey="t2" caption="Cosas" columns={columns} fetcher={fetcher} emptyState={{ title: 'Aún no hay cosas' }} />);
    expect(await screen.findByText('Aún no hay cosas')).toBeInTheDocument();
  });

  it('con búsqueda activa muestra "sin resultados" y limpiar filtros', async () => {
    const fetcher = vi.fn().mockResolvedValue(page([]));
    renderApp(<DataTable<Row> queryKey="t3" caption="Cosas" columns={columns} fetcher={fetcher} />, { route: '/?q=zzz' });
    expect(await screen.findByText('Ningún resultado con estos filtros')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Limpiar filtros' })).toBeInTheDocument();
  });

  it('estado de error con ID de petición copiable y reintento', async () => {
    const fetcher = vi.fn().mockRejectedValue(new ApiError(500, { code: 'INTERNAL_ERROR', request_id: 'REQ-9' }));
    renderApp(<DataTable<Row> queryKey="t4" caption="Cosas" columns={columns} fetcher={fetcher} />);
    expect(await screen.findByTestId('error-state')).toBeInTheDocument();
    expect(screen.getByText(/REQ-9/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reintentar' })).toBeInTheDocument();
  });

  it('el orden se sincroniza con la URL y con la petición al servidor', async () => {
    const fetcher = vi.fn().mockResolvedValue(page([{ id: '1', name: 'Alfa' }]));
    renderApp(<DataTable<Row> queryKey="t5" caption="Cosas" columns={columns} fetcher={fetcher} />);
    await screen.findByText('Alfa');
    const th = screen.getByRole('columnheader', { name: /Nombre/ });
    expect(th).toHaveAttribute('aria-sort', 'none');
    await userEvent.click(screen.getByRole('button', { name: 'Ordenar por Nombre' }));
    await waitFor(() => expect(screen.getByTestId('location').textContent).toContain('sort=name'));
    await waitFor(() => expect(fetcher).toHaveBeenLastCalledWith(expect.objectContaining({ sort: 'name' }), expect.anything()));
    expect(screen.getByRole('columnheader', { name: /Nombre/ })).toHaveAttribute('aria-sort', 'ascending');
    await userEvent.click(screen.getByRole('button', { name: 'Ordenar por Nombre' }));
    await waitFor(() => expect(screen.getByTestId('location').textContent).toContain('sort=-name'));
  });

  it('pagina en servidor leyendo la página de la URL', async () => {
    const fetcher = vi.fn().mockImplementation((p: { page: number }) => Promise.resolve(page([{ id: String(p.page), name: `Fila ${p.page}` }], 60, p.page)));
    renderApp(<DataTable<Row> queryKey="t6" caption="Cosas" columns={columns} fetcher={fetcher} />);
    await screen.findByText('Fila 1');
    await userEvent.click(screen.getByRole('button', { name: 'Página siguiente' }));
    expect(await screen.findByText('Fila 2')).toBeInTheDocument();
    expect(screen.getByTestId('location').textContent).toContain('page=2');
  });

  it('los filtros con valor por defecto se envían y se pueden quitar', async () => {
    const fetcher = vi.fn().mockResolvedValue(page([{ id: '1', name: 'Alfa' }]));
    renderApp(
      <DataTable<Row> queryKey="t7" caption="Cosas" columns={columns} fetcher={fetcher} filters={[{ key: 'is_active', label: 'Activo', type: 'select', default: 'true', options: [{ value: 'true', label: 'Sí' }, { value: 'false', label: 'No' }] }]} />,
    );
    await screen.findByText('Alfa');
    expect(fetcher.mock.calls[0]?.[0]).toMatchObject({ filters: { is_active: 'true' } });
    await userEvent.click(screen.getByRole('button', { name: /Quitar filtro Activo: Sí/ }));
    await waitFor(() => expect(fetcher).toHaveBeenLastCalledWith(expect.objectContaining({ filters: {} }), expect.anything()));
  });

  it('selección masiva con acciones por lote', async () => {
    const fetcher = vi.fn().mockResolvedValue(page([{ id: '1', name: 'Alfa' }, { id: '2', name: 'Beta' }]));
    const onClick = vi.fn();
    renderApp(<DataTable<Row> queryKey="t8" caption="Cosas" columns={columns} fetcher={fetcher} selectable bulkActions={[{ key: 'x', label: 'Desactivar', onClick }]} />);
    await screen.findByText('Alfa');
    await userEvent.click(screen.getByRole('checkbox', { name: 'Seleccionar la página' }));
    expect(screen.getByText('2 seleccionados')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Desactivar' }));
    expect(onClick).toHaveBeenCalledWith([{ id: '1', name: 'Alfa' }, { id: '2', name: 'Beta' }]);
  });

  it('el botón de exportar solo aparece con permiso', async () => {
    const fetcher = vi.fn().mockResolvedValue(page([{ id: '1', name: 'Alfa' }]));
    const { unmount } = renderApp(<DataTable<Row> queryKey="t9" caption="Cosas" columns={columns} fetcher={fetcher} exportPath="/things" exportPermission="x.thing.export" />);
    await screen.findByText('Alfa');
    expect(screen.queryByRole('link', { name: /Exportar CSV/ })).not.toBeInTheDocument();
    unmount();
    renderApp(<DataTable<Row> queryKey="t10" caption="Cosas" columns={columns} fetcher={fetcher} exportPath="/things" exportPermission="x.thing.export" />, { permissions: ['x.thing.export'] });
    const link = await screen.findByRole('link', { name: /Exportar CSV/ });
    expect(link).toHaveAttribute('href', expect.stringContaining('/api/v1/things/export'));
  });

  it('navega con teclado: flechas y Enter abren la fila', async () => {
    const fetcher = vi.fn().mockResolvedValue(page([{ id: '1', name: 'Alfa' }, { id: '2', name: 'Beta' }]));
    renderApp(<DataTable<Row> queryKey="t11" caption="Cosas" columns={columns} fetcher={fetcher} rowHref={(r) => `/cosas/${r.id}`} />);
    const alfa = await screen.findByText('Alfa');
    const row = alfa.closest('tr');
    act(() => row?.focus());
    await userEvent.keyboard('{ArrowDown}{Enter}');
    await waitFor(() => expect(screen.getByTestId('location').textContent).toBe('/cosas/2'));
  });
});

describe('estados', () => {
  it('EmptyState muestra título, ayuda y acción', () => {
    renderApp(<EmptyState title="Vacío" description="Ayuda" action={<button>Crear</button>} />);
    expect(screen.getByText('Vacío')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Crear' })).toBeInTheDocument();
  });
  it('ErrorState 403 no ofrece reintentar', () => {
    renderApp(<ErrorState error={new ApiError(403, { code: 'PERMISSION_DENIED' })} onRetry={() => undefined} />);
    expect(screen.queryByRole('button', { name: 'Reintentar' })).not.toBeInTheDocument();
    expect(screen.getByText('No tienes permiso para ver esto.')).toBeInTheDocument();
  });
});

describe('PermissionGate', () => {
  it('oculta sin permiso y muestra con él', () => {
    const { unmount } = renderApp(<PermissionGate perm="a.b.c"><span>secreto</span></PermissionGate>);
    expect(screen.queryByText('secreto')).not.toBeInTheDocument();
    unmount();
    renderApp(<PermissionGate perm="a.b.c"><span>secreto</span></PermissionGate>, { permissions: ['a.b.c'] });
    expect(screen.getByText('secreto')).toBeInTheDocument();
  });
  it('admite un fallback', () => {
    renderApp(<PermissionGate perm="a.b.c" fallback={<span>sin acceso</span>}><span>secreto</span></PermissionGate>);
    expect(screen.getByText('sin acceso')).toBeInTheDocument();
  });
});

describe('StatusBadge', () => {
  it('usa los tokens verificados y texto visible', () => {
    renderApp(<StatusBadge code="confirmed" />);
    const b = screen.getByText('Confirmado').closest('.erp-badge');
    expect(b).toHaveAttribute('data-status', 'confirmed');
  });
});

function Dec({ init = '', ...p }: { init?: string; decimals?: number; allowNegative?: boolean; min?: string; minExclusive?: boolean }) {
  const [v, setV] = useState(init);
  return <><DecimalInput label="Importe" value={v} onValueChange={setV} {...p} /><output data-testid="out">{v}</output></>;
}

describe('campos de importe y cantidad', () => {
  it('acepta coma, emite punto y formatea al perder el foco', async () => {
    renderApp(<Dec />);
    const input = screen.getByLabelText('Importe');
    await userEvent.type(input, '1234,5');
    expect(screen.getByTestId('out')).toHaveTextContent('1234.5');
    await userEvent.tab();
    expect(screen.getByTestId('out')).toHaveTextContent('1234.50');
    expect((input as HTMLInputElement).value).toMatch(/1\.?234,50/);
  });
  it('rechaza letras y más de un separador con error', async () => {
    renderApp(<Dec />);
    const input = screen.getByLabelText('Importe');
    await userEvent.type(input, '1,2,3');
    await userEvent.tab();
    expect(await screen.findByText('Importe no válido')).toBeInTheDocument();
    expect(screen.getByTestId('out')).not.toHaveTextContent('1.2.3');
  });
  it('no admite negativos salvo que se permita', async () => {
    const { unmount } = renderApp(<Dec />);
    await userEvent.type(screen.getByLabelText('Importe'), '-5');
    await userEvent.tab();
    expect(await screen.findByText('Importe no válido')).toBeInTheDocument();
    unmount();
    renderApp(<Dec allowNegative />);
    await userEvent.type(screen.getByLabelText('Importe'), '-5');
    expect(screen.getByTestId('out')).toHaveTextContent('-5');
  });
  it('MoneyInput muestra la moneda como sufijo', () => {
    renderApp(<MoneyInput label="Precio" value="10.00" onValueChange={() => undefined} currency="EUR" />);
    expect(screen.getByText('EUR')).toBeInTheDocument();
  });
  it('QuantityInput exige mayor que 0 con su mensaje', () => {
    renderApp(<QuantityInput label="Cantidad" value="0" onValueChange={() => undefined} min="0" minExclusive />);
    expect(screen.getByText('La cantidad debe ser mayor que 0')).toBeInTheDocument();
  });
});

describe('fechas', () => {
  it('presets de rango', () => {
    const now = dayjs('2026-05-17');
    expect(computePreset('today', now)).toEqual({ from: '2026-05-17', to: '2026-05-17' });
    expect(computePreset('thisMonth', now)).toEqual({ from: '2026-05-01', to: '2026-05-31' });
    expect(computePreset('lastMonth', now)).toEqual({ from: '2026-04-01', to: '2026-04-30' });
    expect(computePreset('quarter', now)).toEqual({ from: '2026-04-01', to: '2026-06-30' });
    expect(computePreset('year', now)).toEqual({ from: '2026-01-01', to: '2026-12-31' });
  });
  it('T pone hoy, + y - mueven un día', async () => {
    function F() {
      const [v, setV] = useState<string | null>('2026-03-10');
      return <><DateField label="Fecha" value={v} onChange={setV} today="2026-03-15" /><output data-testid="d">{v}</output></>;
    }
    renderApp(<F />);
    const input = screen.getByLabelText('Fecha');
    await userEvent.click(input);
    await userEvent.keyboard('t');
    expect(screen.getByTestId('d')).toHaveTextContent('2026-03-15');
    await userEvent.keyboard('+');
    expect(screen.getByTestId('d')).toHaveTextContent('2026-03-16');
    await userEvent.keyboard('-');
    await userEvent.keyboard('-');
    expect(screen.getByTestId('d')).toHaveTextContent('2026-03-14');
  });
});

describe('diálogos', () => {
  it('ConfirmDialog con peligro enfoca Cancelar y lista consecuencias', () => {
    renderApp(<ConfirmDialog opened title="Eliminar" consequences={['No se puede deshacer']} danger onConfirm={() => undefined} onClose={() => undefined} />);
    expect(screen.getByText('No se puede deshacer')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancelar' })).toHaveAttribute('data-autofocus');
  });
  it('typeToConfirm bloquea el botón hasta escribir la palabra', async () => {
    renderApp(<ConfirmDialog opened title="Eliminar rol" typeToConfirm="ELIMINAR" confirmLabel="Eliminar" danger onConfirm={() => undefined} onClose={() => undefined} />);
    const btn = screen.getByRole('button', { name: 'Eliminar' });
    expect(btn).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/Escribe ELIMINAR/), 'ELIMINAR');
    expect(btn).toBeEnabled();
  });
  it('useConfirm resuelve true al confirmar y false al cancelar', async () => {
    const results: boolean[] = [];
    function C() {
      const confirm = useConfirm();
      return <button onClick={async () => { results.push(await confirm({ title: '¿Seguro?', confirmLabel: 'Sí, seguir' })); }}>abrir</button>;
    }
    renderApp(<C />);
    await userEvent.click(screen.getByText('abrir'));
    await userEvent.click(await screen.findByRole('button', { name: 'Sí, seguir' }));
    await waitFor(() => expect(results).toEqual([true]));
    await userEvent.click(screen.getByText('abrir'));
    await userEvent.click(await screen.findByRole('button', { name: 'Cancelar' }));
    await waitFor(() => expect(results).toEqual([true, false]));
  });
  it('ConflictDialog ofrece recargar y ver mis cambios sin sobrescribir', async () => {
    const onReload = vi.fn();
    renderApp(<ConflictDialog opened onReload={onReload} onCancel={() => undefined} changes={[{ field: 'name', value: '"Nuevo"' }]} />);
    await userEvent.click(screen.getByRole('button', { name: 'Ver mis cambios' }));
    expect(screen.getByText(/"Nuevo"/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Recargar registro' }));
    expect(onReload).toHaveBeenCalled();
  });
});

const formSchema = z.object({ name: z.string().trim().min(1, 'validation.required'), email: z.string() });
type FV = z.infer<typeof formSchema>;
function FormUnderTest({ onSubmit, readOnly = false }: { onSubmit: (v: FV) => Promise<unknown>; readOnly?: boolean }) {
  return (
    <MasterForm<FV> schema={formSchema} defaultValues={{ name: '', email: '' }} onSubmit={onSubmit} readOnly={readOnly} fieldLabels={{ name: 'Nombre' }}>
      <TextField<FV> name="name" label="Nombre" required />
      <TextField<FV> name="email" label="Correo" />
    </MasterForm>
  );
}

describe('MasterForm', () => {
  it('valida con Zod, muestra el resumen de errores y no envía', async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderApp(<FormUnderTest onSubmit={onSubmit} />);
    await userEvent.type(screen.getByLabelText(/Correo/), 'a');
    await userEvent.click(await screen.findByRole('button', { name: 'Guardar' }));
    expect(await screen.findByText('Hay 1 error en el formulario')).toBeInTheDocument();
    expect(screen.getAllByText('Este campo es obligatorio').length).toBeGreaterThan(0);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it('envía los valores válidos y limpia el estado sucio', async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderApp(<FormUnderTest onSubmit={onSubmit} />);
    await userEvent.type(screen.getByLabelText(/Nombre/), 'Ana');
    await userEvent.click(await screen.findByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledWith({ name: 'Ana', email: '' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Guardar' })).not.toBeInTheDocument());
  });

  it('mapea errores de campo del servidor (errors[].field)', async () => {
    const onSubmit = vi.fn().mockRejectedValue(new ApiError(422, { code: 'VALIDATION_ERROR', errors: [{ field: 'email', code: 'DUPLICATE' }] }));
    renderApp(<FormUnderTest onSubmit={onSubmit} />);
    await userEvent.type(screen.getByLabelText(/Nombre/), 'Ana');
    await userEvent.click(await screen.findByRole('button', { name: 'Guardar' }));
    expect(await screen.findAllByText('Ya existe un registro con ese valor')).not.toHaveLength(0);
  });

  it('un 409 VERSION_CONFLICT abre el diálogo de conflicto', async () => {
    const onSubmit = vi.fn().mockRejectedValue(new ApiError(409, { code: 'VERSION_CONFLICT' }));
    renderApp(<FormUnderTest onSubmit={onSubmit} />);
    await userEvent.type(screen.getByLabelText(/Nombre/), 'Ana');
    await userEvent.click(await screen.findByRole('button', { name: 'Guardar' }));
    const dlg = await screen.findByRole('dialog');
    expect(within(dlg).getByText(/Otra persona ha modificado este registro/)).toBeInTheDocument();
  });

  it('Ctrl+S guarda', async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderApp(<FormUnderTest onSubmit={onSubmit} />);
    await userEvent.type(screen.getByLabelText(/Nombre/), 'Ana');
    await userEvent.keyboard('{Control>}s{/Control}');
    await waitFor(() => expect(onSubmit).toHaveBeenCalled());
  });

  it('en solo lectura los campos no se pueden editar y no hay botón de guardar', () => {
    renderApp(<FormUnderTest onSubmit={vi.fn()} readOnly />);
    expect(screen.getByLabelText(/Nombre/)).toHaveAttribute('readonly');
    expect(screen.queryByRole('button', { name: 'Guardar' })).not.toBeInTheDocument();
  });
});
