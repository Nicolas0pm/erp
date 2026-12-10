import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Notifications } from '@mantine/notifications';
import { renderApp } from '@/test-utils';
import { computeTotals, type TaxRef } from './calc';
import { emptyLine, type EditorLine, type LineProductService } from './lineTypes';
import { LinesEditor } from './LinesEditor';
import { TotalsPanel } from './TotalsPanel';

const iva21: TaxRef = { id: 'iva21', name: 'IVA 21 %', rate: '21' };
const iva4: TaxRef = { id: 'iva4', name: 'IVA 4 %', rate: '4' };
const uoms = [{ id: 'u1', code: 'ud', category_id: 'cat' }];

const hits = [{ id: 'p1', sku: 'TAL-18V', name: 'Taladro 18V' }];
function makeService(): LineProductService & { lookup: ReturnType<typeof vi.fn> } {
  return {
    search: vi.fn(async (q: string) => (q.toLowerCase().startsWith('tal') ? hits : [])),
    lookup: vi.fn(async (code: string) => (code === 'TAL-18V' ? hits[0]! : null)),
    defaults: vi.fn(async (h) => ({ product_label: `${h.sku} · ${h.name}`, description: h.name, uom_id: 'u1', uom_category_id: 'cat', unit_price: '52.00', taxes: [iva21] })),
  };
}

// Ejemplo verificado de docs/07 §5.6
const EXAMPLE: EditorLine[] = [
  emptyLine({ product_label: 'A', description: 'Línea A', quantity: '10', uom_id: 'u1', unit_price: '24.50', discount_percent: '10', taxes: [iva21] }),
  emptyLine({ product_label: 'B', description: 'Línea B', quantity: '2', uom_id: 'u1', unit_price: '89.90', taxes: [iva21] }),
  emptyLine({ product_label: 'C', description: 'Línea C', quantity: '5', uom_id: 'u1', unit_price: '12.00', taxes: [iva4] }),
];

function Harness({ initial = [], service = makeService(), includeTax = false, readOnly = false, errors }: { initial?: EditorLine[]; service?: LineProductService; includeTax?: boolean; readOnly?: boolean; errors?: Record<string, string> }) {
  const [lines, setLines] = useState(initial);
  const [incl, setIncl] = useState(includeTax);
  const totals = computeTotals(lines, { pricesIncludeTax: incl });
  return (
    <>
      <Notifications />
      <button type="button" onClick={() => setIncl((v) => !v)}>alternar-precios</button>
      <LinesEditor caption="Líneas" lines={lines} onChange={setLines} productService={service} taxOptions={[iva21, iva4]} uomOptions={uoms} pricesIncludeTax={incl} currency="EUR" readOnly={readOnly} errors={errors}
        trackingColumns={[{ key: 'received', label: 'Recibido' }]} />
      <TotalsPanel totals={totals} currency="EUR" pricesIncludeTax={incl} preview />
      <output data-testid="count">{lines.length}</output>
      <output data-testid="descs">{lines.map((l) => l.description).join('|')}</output>
    </>
  );
}

const count = () => screen.getByTestId('count').textContent;
const descs = () => screen.getByTestId('descs').textContent;

describe('LinesEditor: totales e impuestos (ejemplo de docs/07)', () => {
  it('precios sin impuestos: total 546,76 con IVA 21 % (84,06) e IVA 4 % (2,40)', () => {
    renderApp(<Harness initial={EXAMPLE} />);
    expect(screen.getByTestId('totals-total')).toHaveTextContent('546,76 EUR');
    expect(screen.getByText('84,06')).toBeInTheDocument();
    expect(screen.getByText('2,40')).toBeInTheDocument();
    expect(screen.getByText('TOTAL')).toBeInTheDocument();
  });

  it('precios con impuestos incluidos: total 460,30 y desglose «de los cuales»', async () => {
    renderApp(<Harness initial={EXAMPLE} includeTax />);
    expect(screen.getByTestId('totals-total')).toHaveTextContent('460,30 EUR');
    expect(screen.getByText('de los cuales IVA 21 %')).toBeInTheDocument();
    expect(screen.getByText('69,47')).toBeInTheDocument();
    expect(screen.getByText('2,31')).toBeInTheDocument();
  });

  it('al alternar el modo de precios el total pasa de 546,76 a 460,30 sin tocar las líneas', async () => {
    renderApp(<Harness initial={EXAMPLE} />);
    expect(screen.getByTestId('totals-total')).toHaveTextContent('546,76');
    await userEvent.click(screen.getByRole('button', { name: 'alternar-precios' }));
    expect(screen.getByTestId('totals-total')).toHaveTextContent('460,30');
    expect(screen.getByLabelText('Precio de la línea 1')).toHaveValue('24,50');
  });

  it('el importe de línea se recalcula al editar cantidad y precio', async () => {
    renderApp(<Harness initial={[EXAMPLE[1]!]} />);
    const q = screen.getByLabelText('Cantidad de la línea 1');
    await userEvent.clear(q);
    await userEvent.type(q, '3');
    await userEvent.tab();
    expect(screen.getByTestId('totals-total')).toHaveTextContent('326,34 EUR'); // 3 × 89,90 = 269,70 + 21 % (56,64)
  });
});

describe('LinesEditor: alta, teclado y operaciones de línea', () => {
  it('busca un producto, lo elige con Enter y pasa el foco a Cantidad con los valores por defecto', async () => {
    renderApp(<Harness />);
    const add = screen.getByLabelText('Añadir producto');
    await userEvent.type(add, 'tal');
    const opt = await screen.findByRole('option', { name: /TAL-18V/ });
    expect(opt).toBeInTheDocument();
    await userEvent.keyboard('{Enter}');
    await waitFor(() => expect(count()).toBe('1'));
    expect(screen.getByLabelText('Producto de la línea 1')).toHaveValue('TAL-18V · Taladro 18V');
    expect(screen.getByLabelText('Precio de la línea 1')).toHaveValue('52,00');
    await waitFor(() => expect(screen.getByLabelText('Cantidad de la línea 1')).toHaveFocus());
    expect(screen.getByTestId('totals-total')).toHaveTextContent('62,92 EUR');
  });

  it('código exacto + Enter (escáner) añade la línea; un código desconocido muestra el error sin perder el texto', async () => {
    const service = makeService();
    renderApp(<Harness service={service} />);
    const add = screen.getByLabelText('Añadir producto');
    await userEvent.type(add, 'XXX{Enter}');
    expect(await screen.findByText('No existe ningún producto con el código XXX')).toBeInTheDocument();
    expect(service.lookup).toHaveBeenCalledWith('XXX');
    expect(count()).toBe('0');
    await userEvent.clear(add);
    await userEvent.type(add, 'TAL-18V{Enter}');
    await waitFor(() => expect(count()).toBe('1'));
  });

  it('Enter baja a la misma columna de la fila siguiente', async () => {
    renderApp(<Harness initial={EXAMPLE} />);
    await userEvent.click(screen.getByLabelText('Cantidad de la línea 1'));
    await userEvent.keyboard('{Enter}');
    expect(screen.getByLabelText('Cantidad de la línea 2')).toHaveFocus();
    await userEvent.keyboard('{ArrowDown}');
    expect(screen.getByLabelText('Cantidad de la línea 3')).toHaveFocus();
    await userEvent.keyboard('{ArrowUp}');
    expect(screen.getByLabelText('Cantidad de la línea 2')).toHaveFocus();
  });

  it('Enter en la última fila salta a la fila de alta', async () => {
    renderApp(<Harness initial={EXAMPLE} />);
    await userEvent.click(screen.getByLabelText('Descripción de la línea 3'));
    await userEvent.keyboard('{Enter}');
    expect(screen.getByLabelText('Añadir producto')).toHaveFocus();
  });

  it('Ctrl+Enter añade una línea nueva debajo y enfoca Producto', async () => {
    renderApp(<Harness initial={EXAMPLE} />);
    await userEvent.click(screen.getByLabelText('Cantidad de la línea 1'));
    await userEvent.keyboard('{Control>}{Enter}{/Control}');
    await waitFor(() => expect(count()).toBe('4'));
    expect(descs()).toBe('Línea A||Línea B|Línea C');
    await waitFor(() => expect(screen.getByLabelText('Producto de la línea 2')).toHaveFocus());
  });

  it('Tab desde la última celda de la última fila crea una línea nueva y entra en ella; Mayús+Tab no', async () => {
    renderApp(<Harness initial={[EXAMPLE[0]!]} />);
    screen.getByRole('button', { name: 'Impuestos de la línea 1' }).focus();
    await userEvent.keyboard('{Shift>}{Tab}{/Shift}');
    expect(count()).toBe('1');
    screen.getByRole('button', { name: 'Impuestos de la línea 1' }).focus();
    await userEvent.keyboard('{Tab}');
    await waitFor(() => expect(count()).toBe('2'));
    await waitFor(() => expect(screen.getByLabelText('Producto de la línea 2')).toHaveFocus());
  });

  it('Ctrl+D duplica, Alt+↓ mueve, Ctrl+Supr elimina y Ctrl+Z deshace', async () => {
    renderApp(<Harness initial={EXAMPLE} />);
    await userEvent.click(screen.getByLabelText('Cantidad de la línea 1'));
    await userEvent.keyboard('{Control>}d{/Control}');
    await waitFor(() => expect(count()).toBe('4'));
    expect(descs()).toBe('Línea A|Línea A|Línea B|Línea C');

    await userEvent.click(screen.getByLabelText('Cantidad de la línea 2'));
    await userEvent.keyboard('{Alt>}{ArrowDown}{/Alt}');
    expect(descs()).toBe('Línea A|Línea B|Línea A|Línea C');

    await userEvent.click(screen.getByLabelText('Cantidad de la línea 4'));
    await userEvent.keyboard('{Control>}{Delete}{/Control}');
    await waitFor(() => expect(count()).toBe('3'));
    expect(descs()).toBe('Línea A|Línea B|Línea A');
    expect(await screen.findByRole('button', { name: 'Deshacer' })).toBeInTheDocument();

    await userEvent.click(screen.getByLabelText('Cantidad de la línea 1'));
    await userEvent.keyboard('{Control>}z{/Control}');
    await waitFor(() => expect(count()).toBe('4'));
    expect(descs()).toBe('Línea A|Línea B|Línea A|Línea C');
  });

  it('los botones de fila eliminan y duplican con etiquetas accesibles', async () => {
    renderApp(<Harness initial={EXAMPLE} />);
    await userEvent.click(screen.getByRole('button', { name: 'Eliminar la línea 2' }));
    expect(count()).toBe('2');
    expect(descs()).toBe('Línea A|Línea C');
    await userEvent.click(screen.getByRole('button', { name: 'Duplicar la línea 1' }));
    expect(count()).toBe('3');
  });

  it('los impuestos de una línea se eligen desde el desplegable', async () => {
    renderApp(<Harness initial={[EXAMPLE[0]!]} />);
    await userEvent.click(screen.getByRole('button', { name: 'Impuestos de la línea 1' }));
    const box = await screen.findByRole('checkbox', { name: 'IVA 4 %' });
    await userEvent.click(box);
    expect(screen.getByRole('button', { name: 'Impuestos de la línea 1' })).toHaveTextContent('IVA 21 %, IVA 4 %');
  });
});

describe('LinesEditor: errores, solo lectura y accesibilidad', () => {
  it('muestra el error de servidor por línea y celda con enlace que enfoca la celda', async () => {
    renderApp(<Harness initial={EXAMPLE} errors={{ 'lines.1.quantity': 'La cantidad debe ser mayor que 0' }} />);
    const alert = screen.getByTestId('lines-errors');
    expect(within(alert).getByText(/La cantidad debe ser mayor que 0/)).toBeInTheDocument();
    expect(screen.getByLabelText('La línea 2 tiene errores')).toBeInTheDocument();
    expect(screen.getByLabelText('Cantidad de la línea 2')).toHaveAttribute('aria-invalid', 'true');
    await userEvent.click(within(alert).getByRole('button', { name: 'Línea 2' }));
    expect(screen.getByLabelText('Cantidad de la línea 2')).toHaveFocus();
  });

  it('solo lectura: sin controles ni fila de alta, con columnas de seguimiento y roles de rejilla', () => {
    renderApp(<Harness initial={[{ ...EXAMPLE[0]!, tracking: { received: '4' } }]} readOnly />);
    expect(screen.queryByLabelText('Añadir producto')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Cantidad de la línea 1')).not.toBeInTheDocument();
    expect(screen.getByRole('grid', { name: 'Líneas' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Recibido' })).toBeInTheDocument();
    expect(screen.getAllByRole('gridcell').length).toBeGreaterThan(5);
  });

  it('documento vacío en solo lectura muestra el estado vacío', () => {
    renderApp(<Harness readOnly />);
    expect(screen.getByText('Sin líneas')).toBeInTheDocument();
  });

  it('100 líneas se montan y editan sin problema', async () => {
    const many = Array.from({ length: 100 }, (_, i) => emptyLine({ description: `L${i + 1}`, quantity: '1', uom_id: 'u1', unit_price: '1.00', taxes: [iva21] }));
    const t0 = performance.now();
    renderApp(<Harness initial={many} />);
    expect(count()).toBe('100');
    expect(screen.getByTestId('totals-total')).toHaveTextContent('121,00 EUR');
    expect(performance.now() - t0).toBeLessThan(10_000);
  }, 30_000);
});
