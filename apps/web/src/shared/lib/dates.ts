import dayjs from 'dayjs';
import utc from 'dayjs/plugin/utc';
import timezone from 'dayjs/plugin/timezone';
import customParseFormat from 'dayjs/plugin/customParseFormat';
import 'dayjs/locale/es';

dayjs.extend(utc);
dayjs.extend(timezone);
dayjs.extend(customParseFormat);
dayjs.locale('es');

export { dayjs };

/** Formatos de empresa (`date_format` de la API) a formato dayjs. Por defecto dd/mm/aaaa. */
export function toDayjsFormat(companyFormat: string | undefined): string {
  if (!companyFormat) return 'DD/MM/YYYY';
  return companyFormat.replace(/dd/gi, 'DD').replace(/mm/g, 'MM').replace(/(yyyy|aaaa)/gi, 'YYYY');
}

/** Fecha API (YYYY-MM-DD) a texto de empresa. */
export function formatDate(iso: string | null | undefined, fmt = 'DD/MM/YYYY'): string {
  if (!iso) return '';
  const d = dayjs(iso, 'YYYY-MM-DD', true);
  return d.isValid() ? d.format(fmt) : '';
}

/** Instante UTC a texto en la zona horaria de la empresa. */
export function formatDateTime(iso: string | null | undefined, tz: string, fmt = 'DD/MM/YYYY HH:mm'): string {
  if (!iso) return '';
  const d = dayjs.utc(iso);
  return d.isValid() ? d.tz(tz).format(fmt) : '';
}

export function todayIn(tz: string): string {
  return dayjs().tz(tz).format('YYYY-MM-DD');
}
