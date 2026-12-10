import { describe, expect, it, vi, beforeEach } from 'vitest';
import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ApiError } from '@/api/http';
import { authApi } from '@/api/endpoints';
import { LoginPage } from '@/modules/auth/LoginPage';
import { SessionTimeoutDialog } from './SessionTimeoutDialog';
import { renderApp } from '@/test-utils';
import { makeMe } from '@/test-utils';
import { SessionContext } from './session-context';

describe('LoginPage', () => {
  beforeEach(() => vi.restoreAllMocks());

  it('credenciales incorrectas: alerta sin indicar cuál falla', async () => {
    vi.spyOn(authApi, 'login').mockRejectedValue(new ApiError(401, { code: 'INVALID_CREDENTIALS' }));
    renderApp(<LoginPage />);
    await userEvent.type(screen.getByLabelText(/Correo electrónico/), 'a@b.es');
    await userEvent.type(screen.getByLabelText(/Contraseña/), 'x');
    await userEvent.click(screen.getByRole('button', { name: 'Entrar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Correo o contraseña incorrectos');
  });

  it('cuenta bloqueada: el servidor responde 401 genérico y se muestra el mismo mensaje sin cuenta atrás', async () => {
    vi.spyOn(authApi, 'login').mockRejectedValue(new ApiError(401, { code: 'INVALID_CREDENTIALS' }));
    renderApp(<LoginPage />);
    await userEvent.type(screen.getByLabelText(/Correo electrónico/), 'a@b.es');
    await userEvent.type(screen.getByLabelText(/Contraseña/), 'x');
    await userEvent.click(screen.getByRole('button', { name: 'Entrar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Correo o contraseña incorrectos');
    expect(screen.getByRole('button', { name: 'Entrar' })).toBeEnabled();
    expect(screen.queryByText(/Reintentar en/)).not.toBeInTheDocument();
  });

  it('valida el formulario antes de llamar a la API', async () => {
    const spy = vi.spyOn(authApi, 'login');
    renderApp(<LoginPage />);
    await userEvent.click(screen.getByRole('button', { name: 'Entrar' }));
    expect((await screen.findAllByText('Este campo es obligatorio')).length).toBe(2);
    expect(spy).not.toHaveBeenCalled();
  });
});

describe('SessionTimeoutDialog', () => {
  it('avisa cuando quedan menos de 2 minutos y permite continuar', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const me = makeMe([]);
    me.session.idle_timeout_minutes = 0;
    me.session.idle_expires_at = new Date(Date.now() + 90_000).toISOString();
    const refresh = vi.fn().mockResolvedValue(undefined);
    renderApp(
      <SessionContext.Provider value={{ me, refresh, logout: async () => undefined, switchCompany: async () => undefined }}>
        <SessionTimeoutDialog />
      </SessionContext.Provider>,
    );
    expect(await screen.findByText(/Tu sesión caducará en 1:/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Continuar sesión' }));
    expect(refresh).toHaveBeenCalled();
    await act(async () => { vi.useRealTimers(); });
  });

  it('no avisa si queda mucho tiempo', () => {
    renderApp(<SessionTimeoutDialog />);
    expect(screen.queryByText(/Tu sesión caducará/)).not.toBeInTheDocument();
  });
});
