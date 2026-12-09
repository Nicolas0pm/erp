import type { ReactNode } from 'react';
import {
  Checkbox, MultiSelect, Select, Switch, Textarea, TextInput, type ComboboxData, type TextInputProps,
} from '@mantine/core';
import { Controller, useFormContext, type FieldError, type FieldValues, type Path } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';
import { DateField } from './DateFields';
import { DecimalInput, MoneyInput, PercentInput, QuantityInput } from './DecimalInputs';
import { useCompanyFormat } from '@/shared/hooks/useCompanyFormat';
import { useFormReadOnly } from './formContext';

/** Los mensajes de Zod son claves i18n `validation.*`; los del servidor ya vienen traducidos. */
export function errorText(t: TFunction, error: FieldError | undefined): string | undefined {
  const m = error?.message;
  if (!m) return undefined;
  return m.startsWith('validation.') ? t(m) : m;
}

interface Base<T extends FieldValues> {
  name: Path<T>;
  label: string;
  description?: ReactNode;
  required?: boolean;
  disabled?: boolean;
  readOnly?: boolean;
}

export function TextField<T extends FieldValues>({
  name, label, description, required, disabled, readOnly, ...rest
}: Base<T> & Omit<TextInputProps, 'name' | 'label' | 'description' | 'required' | 'value' | 'onChange' | 'error'> & { onBlurExtra?: (v: string) => void }) {
  const roCtx = useFormReadOnly();
  const { t } = useTranslation();
  const { control } = useFormContext<T>();
  const { onBlurExtra, ...inputProps } = rest;
  return (
    <Controller
      name={name}
      control={control}
      render={({ field, fieldState }) => (
        <TextInput
          {...inputProps}
          {...field}
          value={(field.value as string | null | undefined) ?? ''}
          label={label}
          description={description}
          withAsterisk={required}
          required={required}
          disabled={disabled}
          readOnly={readOnly || roCtx}
          error={errorText(t, fieldState.error)}
          onBlur={() => { field.onBlur(); onBlurExtra?.(String(field.value ?? '')); }}
        />
      )}
    />
  );
}

export function TextareaField<T extends FieldValues>({ name, label, description, required, disabled, readOnly }: Base<T>) {
  const roCtx = useFormReadOnly();
  const { t } = useTranslation();
  const { control } = useFormContext<T>();
  return (
    <Controller
      name={name}
      control={control}
      render={({ field, fieldState }) => (
        <Textarea {...field} value={(field.value as string | null | undefined) ?? ''} label={label} description={description} withAsterisk={required} disabled={disabled} readOnly={readOnly || roCtx} error={errorText(t, fieldState.error)} />
      )}
    />
  );
}

export function SelectField<T extends FieldValues>({
  name, label, description, required, disabled, readOnly, data, clearable, searchable, placeholder,
}: Base<T> & { data: ComboboxData; clearable?: boolean; searchable?: boolean; placeholder?: string }) {
  const roCtx = useFormReadOnly();
  const { t } = useTranslation();
  const { control } = useFormContext<T>();
  return (
    <Controller
      name={name}
      control={control}
      render={({ field, fieldState }) => (
        <Select
          data={data}
          name={field.name}
          ref={field.ref}
          value={(field.value as string | null | undefined) || null}
          onChange={(v) => field.onChange(v ?? '')}
          onBlur={field.onBlur}
          label={label}
          description={description}
          withAsterisk={required}
          disabled={disabled}
          readOnly={readOnly || roCtx}
          clearable={clearable}
          allowDeselect={clearable}
          searchable={searchable}
          placeholder={placeholder}
          error={errorText(t, fieldState.error)}
        />
      )}
    />
  );
}

export function MultiSelectField<T extends FieldValues>({
  name, label, description, disabled, readOnly, data, placeholder,
}: Base<T> & { data: ComboboxData; placeholder?: string }) {
  const roCtx = useFormReadOnly();
  const { t } = useTranslation();
  const { control } = useFormContext<T>();
  return (
    <Controller
      name={name}
      control={control}
      render={({ field, fieldState }) => (
        <MultiSelect data={data} name={field.name} ref={field.ref} value={(field.value as string[] | undefined) ?? []} onChange={field.onChange} onBlur={field.onBlur} label={label} description={description} disabled={disabled} readOnly={readOnly || roCtx} placeholder={placeholder} searchable error={errorText(t, fieldState.error)} />
      )}
    />
  );
}

export function CheckboxField<T extends FieldValues>({ name, label, description, disabled, readOnly }: Base<T>) {
  const roCtx = useFormReadOnly();
  const { control } = useFormContext<T>();
  return (
    <Controller
      name={name}
      control={control}
      render={({ field }) => (
        <Checkbox name={field.name} ref={field.ref} checked={Boolean(field.value)} onChange={(e) => field.onChange(e.currentTarget.checked)} onBlur={field.onBlur} label={label} description={description} disabled={disabled || readOnly || roCtx} />
      )}
    />
  );
}

export function SwitchField<T extends FieldValues>({ name, label, description, disabled, readOnly }: Base<T>) {
  const roCtx = useFormReadOnly();
  const { control } = useFormContext<T>();
  return (
    <Controller
      name={name}
      control={control}
      render={({ field }) => (
        <Switch name={field.name} ref={field.ref} checked={Boolean(field.value)} onChange={(e) => field.onChange(e.currentTarget.checked)} onBlur={field.onBlur} label={label} description={description} disabled={disabled || readOnly || roCtx} />
      )}
    />
  );
}

type DecimalFieldProps<T extends FieldValues> = Base<T> & { decimals?: number; allowNegative?: boolean; min?: string; minExclusive?: boolean };

function useDecimalController<T extends FieldValues>() {
  return useFormContext<T>().control;
}

export function MoneyField<T extends FieldValues>({ name, label, description, required, disabled, readOnly, currency, ...rest }: DecimalFieldProps<T> & { currency?: string }) {
  const roCtx = useFormReadOnly();
  const { t } = useTranslation();
  const f = useCompanyFormat();
  const control = useDecimalController<T>();
  return (
    <Controller name={name} control={control} render={({ field, fieldState }) => (
      <MoneyInput {...rest} inputRef={field.ref} name={field.name} label={label} description={description} withAsterisk={required} disabled={disabled} readOnly={readOnly || roCtx} locale={f.locale} currency={currency ?? f.currency} value={(field.value as string | null | undefined) ?? ''} onValueChange={field.onChange} onBlur={field.onBlur} error={errorText(t, fieldState.error)} />
    )} />
  );
}

export function QuantityField<T extends FieldValues>({ name, label, description, required, disabled, readOnly, uom, ...rest }: DecimalFieldProps<T> & { uom?: string }) {
  const roCtx = useFormReadOnly();
  const { t } = useTranslation();
  const f = useCompanyFormat();
  const control = useDecimalController<T>();
  return (
    <Controller name={name} control={control} render={({ field, fieldState }) => (
      <QuantityInput {...rest} inputRef={field.ref} name={field.name} label={label} description={description} withAsterisk={required} disabled={disabled} readOnly={readOnly || roCtx} locale={f.locale} uom={uom} value={(field.value as string | null | undefined) ?? ''} onValueChange={field.onChange} onBlur={field.onBlur} error={errorText(t, fieldState.error)} />
    )} />
  );
}

export function PercentField<T extends FieldValues>({ name, label, description, required, disabled, readOnly }: Base<T>) {
  const roCtx = useFormReadOnly();
  const { t } = useTranslation();
  const f = useCompanyFormat();
  const control = useDecimalController<T>();
  return (
    <Controller name={name} control={control} render={({ field, fieldState }) => (
      <PercentInput inputRef={field.ref} name={field.name} label={label} description={description} withAsterisk={required} disabled={disabled} readOnly={readOnly || roCtx} locale={f.locale} value={(field.value as string | null | undefined) ?? ''} onValueChange={field.onChange} onBlur={field.onBlur} error={errorText(t, fieldState.error)} />
    )} />
  );
}

/** Decimal genérico (tasas de impuesto y cambio) con signo opcional. */
export function DecimalField<T extends FieldValues>({ name, label, description, required, disabled, readOnly, decimals = 6, allowNegative, ...rest }: DecimalFieldProps<T>) {
  const roCtx = useFormReadOnly();
  const { t } = useTranslation();
  const f = useCompanyFormat();
  const control = useDecimalController<T>();
  return (
    <Controller name={name} control={control} render={({ field, fieldState }) => (
      <DecimalInput {...rest} inputRef={field.ref} name={field.name} label={label} description={description} withAsterisk={required} disabled={disabled} readOnly={readOnly || roCtx} decimals={decimals} allowNegative={allowNegative} locale={f.locale} value={(field.value as string | null | undefined) ?? ''} onValueChange={field.onChange} onBlur={field.onBlur} error={errorText(t, fieldState.error)} />
    )} />
  );
}

export function DateFormField<T extends FieldValues>({ name, label, description, required, disabled, min, max }: Base<T> & { min?: string; max?: string }) {
  const { t } = useTranslation();
  const f = useCompanyFormat();
  const { control } = useFormContext<T>();
  return (
    <Controller name={name} control={control} render={({ field, fieldState }) => (
      <DateField label={label} description={description} required={required} disabled={disabled} min={min} max={max} format={f.dateFormat} value={(field.value as string | null | undefined) || null} onChange={(v) => field.onChange(v ?? '')} error={errorText(t, fieldState.error)} />
    )} />
  );
}
