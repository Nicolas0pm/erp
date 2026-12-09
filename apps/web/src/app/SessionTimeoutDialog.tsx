import { useEffect, useState } from 'react';
import { Button, Group, Modal, Text } from '@mantine/core';
import { useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { getLastActivity } from '@/api/http';
import { formatCountdown, idleExpiryMs, remainingSeconds } from '@/shared/lib/session';
import { expireSession } from './session';
import { useSession } from './session-context';

export const WARN_SECONDS = 120;

/** Aviso 2 minutos antes de caducar por inactividad (idle_expires_at); "Continuar" renueva con /auth/me. */
export function SessionTimeoutDialog() {
  const { t } = useTranslation();
  const { me, refresh, logout } = useSession();
  const qc = useQueryClient();
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const expiry = idleExpiryMs({
    idleExpiresAt: me.session.idle_expires_at,
    idleTimeoutMinutes: me.session.idle_timeout_minutes,
    lastActivityMs: getLastActivity(),
  });
  const remaining = remainingSeconds(expiry, now);
  const expired = remaining === 0;

  useEffect(() => {
    if (expired) expireSession(qc);
  }, [expired, qc]);

  return (
    <Modal opened={remaining > 0 && remaining <= WARN_SECONDS} onClose={() => void refresh()} title={t('session.title')} closeOnClickOutside={false} transitionProps={{ duration: 0 }}>
      <Text role="timer" aria-live="polite" mb="md">
        {t('session.expiresIn', { time: formatCountdown(remaining) })}
      </Text>
      <Group justify="flex-end">
        <Button variant="default" onClick={() => void logout()}>{t('actions.logout')}</Button>
        <Button onClick={() => void refresh()} data-autofocus>{t('session.continue')}</Button>
      </Group>
    </Modal>
  );
}
