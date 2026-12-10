import type { ReactNode } from 'react';
import { Group, SegmentedControl, SimpleGrid, Stack, Text, Textarea, Select, Input } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { DateField } from '@/shared/components/DateFields';
import { usePaymentTermOptions } from '@/modules/masterdata/lookups';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { PartnerSelect } from './PartnerSelect';

export interface CommonHeader {
  partner_id: string;
  partner_label: string;
  date: string;
  payment_term_id: string;
  prices_include_tax: boolean;
  notes: string;
}

export interface CommonFieldsProps<H extends CommonHeader> {
  header: H;
  onChange: (patch: Partial<H>) => void;
  /** Se invoca al cambiar el modo de precios; debe confirmar si hay líneas (devuelve false para cancelar). */
  onPricesModeChange: (includeTax: boolean) => Promise<boolean>;
  readOnly: boolean;
  errors: Record<string, string>;
  /** Campos propios del documento (almacén, fecha esperada, nº de factura del proveedor...). */
  extra?: ReactNode;
  partnerLabel: string;
  /** Tipo de tercero del selector (por defecto proveedores). */
  partnerKind?: 'customers' | 'suppliers';
  /** Campos bloqueados aunque el documento sea editable (rectificativa: tercero, condición de pago y modo de precios). */
  locked?: ('partner' | 'paymentTerm' | 'prices')[];
}

/** Campos comunes de la cabecera de documentos de compra: proveedor, fecha, condición de pago, modo de precios y notas. */
export function CommonFields<H extends CommonHeader>({ header, onChange, onPricesModeChange, readOnly, errors, extra, partnerLabel, partnerKind = 'suppliers', locked = [] }: CommonFieldsProps<H>) {
  const { t } = useTranslation('docs');
  const f = useCompanyFormat();
  const terms = usePaymentTermOptions();
  return (
    <Stack gap="sm">
      <SimpleGrid cols={{ base: 1, sm: 2, lg: 3 }}>
        <PartnerSelect
          kind={partnerKind}
          label={partnerLabel}
          withAsterisk
          value={header.partner_id || null}
          selectedLabel={header.partner_label}
          readOnly={readOnly || locked.includes('partner')}
          error={errors.partner_id}
          onChange={(v, o) => onChange({ partner_id: v ?? '', partner_label: o?.label ?? '' } as Partial<H>)}
        />
        <DateField label={t('fields.date')} required value={header.date || null} onChange={(v) => onChange({ date: v ?? '' } as Partial<H>)} format={f.dateFormat} disabled={readOnly} clearable={false} error={errors.date} />
        {extra}
        <Select
          label={t('fields.paymentTerm')}
          data={terms}
          value={header.payment_term_id || null}
          onChange={(v) => onChange({ payment_term_id: v ?? '' } as Partial<H>)}
          clearable
          readOnly={readOnly || locked.includes('paymentTerm')}
          error={errors.payment_term_id}
        />
        <Input.Wrapper label={t('fields.prices')}>
          <Group mt={2}>
            <SegmentedControl
              size="sm"
              aria-label={t('fields.prices')}
              value={header.prices_include_tax ? 'incl' : 'excl'}
              disabled={readOnly || locked.includes('prices')}
              data={[{ value: 'excl', label: t('fields.pricesExcl') }, { value: 'incl', label: t('fields.pricesIncl') }]}
              onChange={(v) => {
                const incl = v === 'incl';
                void onPricesModeChange(incl).then((ok) => ok && onChange({ prices_include_tax: incl } as Partial<H>));
              }}
            />
          </Group>
        </Input.Wrapper>
      </SimpleGrid>
      <Textarea label={t('fields.notes')} value={header.notes} readOnly={readOnly} onChange={(e) => onChange({ notes: e.currentTarget.value } as Partial<H>)} autosize minRows={1} maxRows={4} error={errors.notes} />
      {!readOnly && <Text size="xs" c="dimmed">{t('fields.pricesHint')}</Text>}
    </Stack>
  );
}
