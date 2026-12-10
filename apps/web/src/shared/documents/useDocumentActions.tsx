import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { Button, List, Text } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { isApiError } from '@/api/http';
import { errorMessage } from '@/shared/lib/errors';

/**
 * Ejecución de transiciones de estado de un documento: una a la vez (`busy`), con toast de éxito,
 * invalidación de cachés y el error 409/422 disponible para el aviso de la cabecera (con `errors[]` por línea).
 */
export function useDocumentActions(invalidate: readonly (readonly unknown[])[]) {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const qc = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const runRef = useRef<(<T>(key: string, fn: () => Promise<T>, successMessage?: string) => Promise<T | undefined>) | null>(null);

  const run = useCallback(
    async <T,>(key: string, fn: () => Promise<T>, successMessage?: string): Promise<T | undefined> => {
      setBusy(key);
      setError(null);
      try {
        const r = await fn();
        await Promise.all(invalidate.map((k) => qc.invalidateQueries({ queryKey: [...k] })));
        if (successMessage) notifications.show({ color: 'green', message: successMessage });
        return r;
      } catch (e) {
        if (isApiError(e)) {
          setError(
            <>
              <Text size="sm">{errorMessage(tc, e)}</Text>
              {e.errors.length > 0 && (
                <List size="sm" mt={4}>
                  {e.errors.map((f, i) => (
                    <List.Item key={i}>{f.field}: {tc(`errors.codes.${f.code}`, { defaultValue: f.code, ...(f.params ?? {}) })}</List.Item>
                  ))}
                </List>
              )}
              {e.requestId && <Text size="xs" c="dimmed">{tc('errors.requestId')}: {e.requestId}</Text>}
              {e.code === 'CONCURRENT_MODIFICATION' && <Button size="compact-xs" variant="default" mt={4} onClick={() => void runRef.current?.(key, fn, successMessage)}>{tc('actions.retry')}</Button>}
            </>,
          );
        } else setError(<Text size="sm">{t('doc.unexpected')}</Text>);
        return undefined;
      } finally {
        setBusy(null);
      }
    },
    [invalidate, qc, t, tc],
  );

  useEffect(() => {
    runRef.current = run;
  }, [run]);
  return { busy, error, run, clearError: () => setError(null) };
}
