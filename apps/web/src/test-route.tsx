import type { ReactNode } from 'react';
import { Route as RRRoute, Routes } from 'react-router';

/** Monta un elemento bajo una ruta con parámetros para las pruebas. */
export function Route({ path, children }: { path: string; children: ReactNode }) {
  return (
    <Routes>
      <RRRoute path={path} element={children} />
    </Routes>
  );
}
