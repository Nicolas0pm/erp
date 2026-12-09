import type { ReactNode } from 'react';
import { Group, Stack } from '@mantine/core';

/** Cuerpo del documento + columna lateral (documentos relacionados) de 300 px en `lg`; apilada debajo en pantallas menores. */
export function DocumentLayout({ aside, children }: { aside?: ReactNode; children: ReactNode }) {
  return (
    <Group align="flex-start" gap="lg" wrap="wrap">
      <Stack gap="md" style={{ flex: '1 1 640px', minWidth: 0 }}>{children}</Stack>
      {aside && <div style={{ flex: '0 0 300px', maxWidth: '100%' }}>{aside}</div>}
    </Group>
  );
}
