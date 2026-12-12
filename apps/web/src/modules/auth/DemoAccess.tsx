import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import { Alert, Button, Divider, Group, Stack, Text } from '@mantine/core';
import { IconEye } from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router';
import { useTranslation } from 'react-i18next';
import { authApi } from '@/api/endpoints';
import { isApiError, netStore } from '@/api/http';
import { ME_KEY, clearSessionExpired } from '@/app/session';

type Status = 'idle' | 'unavailable' | 'tooMany' | 'notReady' | 'failed';

export const DEMO_RETRY_MS = 10_000;
export const DEMO_MAX_TRIES = 24; // ~4 min

/** Botón "Ver demo": abre una sesión de solo lectura con datos ficticios, sin credenciales. */
export function DemoAccess({ next }: { next: string }) {
  const { t } = useTranslation('auth');
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [pending, setPending] = useState(false);
  const [preparing, setPreparing] = useState(false);
  const [status, setStatus] = useState<Status>('idle');
  const cancelled = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  // Render Free duerme el servidor: tras 3 s sin respuesta se avisa de que está arrancando.
  const slow = useSyncExternalStore(netStore.subscribe, () => netStore.getSnapshot().slow);

  useEffect(() => () => {
    cancelled.current = true;
    clearTimeout(timer.current);
  }, []);

  const attempt = async (tries: number) => {
    try {
      const me = await authApi.demo();
      if (cancelled.current) return;
      clearSessionExpired();
      qc.setQueryData(ME_KEY, me);
      void navigate(next, { replace: true });
    } catch (e) {
      if (cancelled.current) return;
      if (!isApiError(e)) throw e;
      // 503 DEMO_NOT_READY: la demo se está sembrando (primer arranque); se reintenta cada ~10 s hasta 4 min.
      if (e.status === 503 && e.code === 'DEMO_NOT_READY') {
        if (tries < DEMO_MAX_TRIES) {
          setPreparing(true);
          timer.current = setTimeout(() => void attempt(tries + 1), DEMO_RETRY_MS);
          return;
        }
        setStatus('notReady');
      } else if (e.status === 404) setStatus('unavailable');
      else if (e.status === 429) setStatus('tooMany');
      else setStatus('failed');
      setPending(false);
      setPreparing(false);
    }
  };

  const start = () => {
    cancelled.current = false;
    setPending(true);
    setPreparing(false);
    setStatus('idle');
    void attempt(1);
  };
  const cancel = () => {
    cancelled.current = true;
    clearTimeout(timer.current);
    setPending(false);
    setPreparing(false);
  };

  if (status === 'unavailable') {
    return <Alert color="gray" role="status">{t('demo.unavailable')}</Alert>;
  }
  return (
    <Stack gap="xs">
      {status === 'tooMany' && <Alert color="yellow" role="alert">{t('demo.tooMany')}</Alert>}
      {status === 'notReady' && <Alert color="yellow" role="alert">{t('demo.notReady')}</Alert>}
      {status === 'failed' && <Alert color="red" role="alert">{t('demo.failed')}</Alert>}
      <Button size="md" fullWidth leftSection={<IconEye size={18} aria-hidden />} loading={pending} onClick={start}>
        {t('demo.button')}
      </Button>
      <Text size="sm" c="dimmed">{t('demo.hint')}</Text>
      {pending && preparing && (
        <Alert color="blue" role="status" data-testid="demo-preparing">
          <Group justify="space-between" wrap="nowrap">
            <span>{t('demo.preparing')}</span>
            <Button size="compact-sm" variant="default" onClick={cancel}>{t('demo.cancel')}</Button>
          </Group>
        </Alert>
      )}
      {pending && !preparing && slow && <Alert color="yellow" role="status" data-testid="demo-waking">{t('demo.waking')}</Alert>}
      <Divider label={t('demo.or')} labelPosition="center" mt="xs" />
    </Stack>
  );
}
