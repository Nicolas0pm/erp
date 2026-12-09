import { useSyncExternalStore } from 'react';
import { Alert, Loader } from '@mantine/core';
import { IconWifiOff } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { netStore } from '@/api/http';

function subscribeOnline(cb: () => void) {
  window.addEventListener('online', cb);
  window.addEventListener('offline', cb);
  return () => {
    window.removeEventListener('online', cb);
    window.removeEventListener('offline', cb);
  };
}

export function useOnline(): boolean {
  return useSyncExternalStore(subscribeOnline, () => navigator.onLine, () => true);
}

/** Aviso cuando alguna petición tarda más de 3 s (Render Free duerme el servidor). */
export function ServerWakeBanner() {
  const { t } = useTranslation();
  const net = useSyncExternalStore(netStore.subscribe, netStore.getSnapshot);
  if (!net.slow) return null;
  return (
    <Alert role="status" color="yellow" variant="light" icon={<Loader size="xs" />} radius={0} data-testid="wake-banner">
      {t('banners.serverWake')}
    </Alert>
  );
}

export function OfflineBanner() {
  const { t } = useTranslation();
  const online = useOnline();
  if (online) return null;
  return (
    <Alert role="status" color="red" variant="light" icon={<IconWifiOff size={18} aria-hidden />} radius={0}>
      {t('banners.offline')}
    </Alert>
  );
}
