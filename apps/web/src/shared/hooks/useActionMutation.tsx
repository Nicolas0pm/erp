import { useEffect, useRef } from 'react';
import { Button, Group, Text } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { isApiError } from '@/api/http';
import { errorMessage } from '@/shared/lib/errors';

export interface ActionMutationOptions<TData, TVars> {
  mutationFn: (vars: TVars) => Promise<TData>;
  /** Claves de caché a invalidar al terminar bien (prefijos). */
  invalidate?: string[];
  successMessage?: string;
  onSuccess?: (data: TData, vars: TVars) => void;
}

/** Mutación con toast de éxito y de error (con request_id), e invalidación de listados. */
export function useActionMutation<TData, TVars = void>(opts: ActionMutationOptions<TData, TVars>) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const retryRef = useRef<((vars: TVars) => void) | null>(null);
  const mutation = useMutation({
    mutationFn: opts.mutationFn,
    onSuccess: async (data, vars) => {
      for (const k of opts.invalidate ?? []) await qc.invalidateQueries({ queryKey: [k] });
      if (opts.successMessage) notifications.show({ color: 'green', message: opts.successMessage, autoClose: 4000 });
      opts.onSuccess?.(data, vars);
    },
    onError: (e, vars) => {
      const text = isApiError(e) && e.requestId ? `${errorMessage(t, e)} (${t('errors.requestId')}: ${e.requestId})` : errorMessage(t, e);
      // 409 CONCURRENT_MODIFICATION (con Retry-After): es transitorio, se ofrece reintentar.
      const retryable = isApiError(e) && e.code === 'CONCURRENT_MODIFICATION';
      notifications.show({
        color: 'red',
        title: t('errors.actionFailed'),
        message: retryable ? (
          <Group gap="sm" wrap="nowrap">
            <Text size="sm">{text}</Text>
            <Button size="compact-xs" variant="default" onClick={() => retryRef.current?.(vars)}>{t('actions.retry')}</Button>
          </Group>
        ) : text,
        autoClose: retryable ? false : 10000,
      });
    },
  });
  useEffect(() => {
    retryRef.current = (vars) => mutation.mutate(vars);
  });
  return mutation;
}
