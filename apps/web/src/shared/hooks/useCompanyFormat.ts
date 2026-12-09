import { useCallback, useMemo } from 'react';
import { useSession } from '@/app/session-context';
import { formatDate, formatDateTime, toDayjsFormat } from '@/shared/lib/dates';
import { formatDecimal } from '@/shared/lib/money';

/** Formato de importes, cantidades y fechas según la empresa activa (evita Intl repartido). */
export function useCompanyFormat() {
  const { me } = useSession();
  const c = me.active_company;
  const dateFmt = toDayjsFormat(c.date_format);
  const money = useCallback((v: string, decimals = 2) => formatDecimal(v, c.locale, decimals), [c.locale]);
  const qty = useCallback((v: string, decimals = 2) => formatDecimal(v, c.locale, 0, decimals), [c.locale]);
  const date = useCallback((v: string | null | undefined) => formatDate(v, dateFmt), [dateFmt]);
  const dateTime = useCallback(
    (v: string | null | undefined) => formatDateTime(v, c.timezone, `${dateFmt} HH:mm`),
    [c.timezone, dateFmt],
  );
  return useMemo(
    () => ({ locale: c.locale, timezone: c.timezone, currency: c.base_currency, dateFormat: dateFmt, money, qty, date, dateTime }),
    [c, dateFmt, money, qty, date, dateTime],
  );
}
