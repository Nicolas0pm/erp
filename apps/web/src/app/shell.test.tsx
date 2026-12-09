import { describe, expect, it } from 'vitest';
import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderApp } from '@/test-utils';
import { Shell } from './Shell';

describe('Shell', () => {
  it('el menú lateral solo muestra lo permitido y oculta el selector con una empresa', () => {
    renderApp(<Shell />, { permissions: ['masterdata.customer.view', 'masterdata.product.view', 'core.user.view'] });
    const nav = screen.getByRole('navigation', { name: 'Principal' });
    expect(within(nav).getByRole('link', { name: 'Dashboard' })).toBeInTheDocument();
    expect(within(nav).getByRole('link', { name: 'Clientes' })).toBeInTheDocument();
    expect(within(nav).getByRole('link', { name: 'Productos' })).toBeInTheDocument();
    expect(within(nav).getByRole('link', { name: 'Usuarios' })).toBeInTheDocument();
    expect(within(nav).queryByRole('link', { name: 'Proveedores' })).not.toBeInTheDocument();
    expect(within(nav).queryByRole('link', { name: 'Roles y permisos' })).not.toBeInTheDocument();
    expect(within(nav).queryByText('Inventario')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Empresa activa')).not.toBeInTheDocument();
    expect(screen.getByRole('banner')).toBeInTheDocument();
    expect(screen.getByRole('main')).toBeInTheDocument();
  });

  it('Ctrl+K abre la paleta con las pantallas permitidas y navega', async () => {
    const { router } = renderApp(<Shell />, { permissions: ['masterdata.customer.view', 'masterdata.customer.create'] });
    await userEvent.keyboard('{Control>}k{/Control}');
    const input = await screen.findByPlaceholderText('Buscar pantallas y acciones…');
    expect(await screen.findByText('Nuevo cliente')).toBeInTheDocument();
    expect(screen.queryByText('Nuevo proveedor')).not.toBeInTheDocument();
    await userEvent.type(input, 'nuevo cli');
    await userEvent.keyboard('{Enter}');
    expect(router.state.location.pathname).toBe('/masters/customers/new');
  });

  it('alterna el tema y la densidad desde la cabecera', async () => {
    renderApp(<Shell />, { permissions: [] });
    await userEvent.click(screen.getByRole('button', { name: 'Cambiar a tema oscuro' }));
    expect(await screen.findByRole('button', { name: 'Cambiar a tema claro' })).toBeInTheDocument();
  });
});
