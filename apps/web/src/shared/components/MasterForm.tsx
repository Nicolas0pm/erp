import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Alert, Anchor, Button, Group, List, Paper, Stack, Text } from '@mantine/core';
import { useHotkeys } from '@mantine/hooks';
import { notifications } from '@mantine/notifications';
import { zodResolver } from '@hookform/resolvers/zod';
import {
  FormProvider, useForm, type DefaultValues, type FieldErrors, type FieldValues, type Path, type Resolver, type UseFormReturn,
} from 'react-hook-form';
import { useBlocker } from 'react-router';
import { useTranslation } from 'react-i18next';
import type { z } from 'zod';
import { isApiError } from '@/api/http';
import { ConfirmDialog } from './ConfirmDialog';
import { ConflictDialog, type LocalChange } from './ConflictDialog';
import { useReadOnly } from '@/shared/hooks/useReadOnly';
import { ReadOnlyContext } from './formContext';

/** `lines[2].quantity` (API) -> `lines.2.quantity` (react-hook-form). */
export function apiFieldToPath(field: string): string {
  return field.replace(/\[(\d+)\]/g, '.$1');
}

export interface FlatError {
  name: string;
  message: string;
}

export function flattenErrors(errors: FieldErrors, prefix = ''): FlatError[] {
  const out: FlatError[] = [];
  for (const [key, val] of Object.entries(errors)) {
    if (!val || typeof val !== 'object') continue;
    const name = prefix ? `${prefix}.${key}` : key;
    const v = val as { message?: unknown; type?: unknown; ref?: unknown };
    if (typeof v.message === 'string' && v.message !== '') out.push({ name, message: v.message });
    else if (key !== 'ref' && key !== 'root') out.push(...flattenErrors(val as FieldErrors, name));
  }
  return out;
}

/** true si algún error cuelga de alguno de los prefijos (para marcar pestañas con errores). */
export function hasErrorsIn(errors: FieldErrors, prefixes: readonly string[]): boolean {
  const names = flattenErrors(errors).map((e) => e.name);
  return names.some((n) => prefixes.some((p) => n === p || n.startsWith(`${p}.`)));
}

export interface MasterFormProps<TValues extends FieldValues> {
  schema: z.ZodType;
  defaultValues: DefaultValues<TValues>;
  /** Debe lanzar el error de la API para que se mapee a los campos. Devolver `false` = no se guardó (el formulario sigue con cambios). */
  onSubmit: (values: TValues) => Promise<unknown>;
  onCancel?: () => void;
  /** Se invoca al elegir "Recargar" tras un 409 VERSION_CONFLICT. */
  onReload?: () => void;
  readOnly?: boolean;
  /** `page`: barra inferior sticky al haber cambios. `inline`: botones al final (cajones/modales). */
  layout?: 'page' | 'inline';
  submitLabel?: string;
  /** Etiquetas legibles por campo para el resumen de errores. */
  fieldLabels?: Record<string, string>;
  /** Pide confirmación al salir con cambios sin guardar (solo layout page). */
  guardUnsaved?: boolean;
  children: ReactNode | ((form: UseFormReturn<TValues>) => ReactNode);
}

/** Formulario de maestro: RHF + Zod, errores de servidor por campo, Ctrl+S, aviso de cambios y conflicto de versión. */
export function MasterForm<TValues extends FieldValues>({
  schema, defaultValues, onSubmit, onCancel, onReload, readOnly: readOnlyProp = false, layout = 'page', submitLabel, fieldLabels = {},
  guardUnsaved = layout === 'page', children,
}: MasterFormProps<TValues>) {
  const { t } = useTranslation();
  const readOnly = useReadOnly() || readOnlyProp;
  const form = useForm<TValues>({
    resolver: zodResolver(schema as never) as unknown as Resolver<TValues>,
    defaultValues,
    mode: 'onBlur',
  });
  const { handleSubmit, setError, setFocus, reset, formState } = form;
  const { isDirty, isSubmitting, submitCount, errors } = formState;
  const [conflict, setConflict] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const summaryRef = useRef<HTMLDivElement>(null);

  const submit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      const saved = await onSubmit(values);
      if (saved !== false) reset(values);
    } catch (e) {
      if (!isApiError(e)) throw e;
      if (e.code === 'VERSION_CONFLICT') {
        setConflict(true);
        return;
      }
      let mapped = 0;
      for (const fe of e.errors) {
        const path = apiFieldToPath(fe.field);
        const text = t(`errors.codes.${fe.code}`, { defaultValue: t('errors.invalidField'), ...(fe.params ?? {}) });
        setError(path as Path<TValues>, { type: 'server', message: text });
        mapped += 1;
      }
      if (mapped === 0) {
        const msg = t(`errors.codes.${e.code}`, { defaultValue: e.detail ?? t('errors.generic') });
        setFormError(msg);
        notifications.show({ color: 'red', title: t('errors.saveFailed'), message: msg });
      }
    }
  });

  useHotkeys([['mod+S', (ev) => { ev.preventDefault(); if (!readOnly) void submit(); }]], [], true);

  const flat = useMemo(() => flattenErrors(errors), [errors]);
  const showSummary = (flat.length > 0 && submitCount > 0) || formError !== null;
  useEffect(() => {
    if (showSummary) summaryRef.current?.focus();
  }, [showSummary, submitCount]);

  // Cambios sin guardar
  const dirty = guardUnsaved && isDirty && !isSubmitting && !readOnly;
  // Solo se bloquea el cambio de ruta; cambiar de pestaña (?tab=) o de filtros no cuenta como salir.
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && currentLocation.pathname !== nextLocation.pathname);
  useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', h);
    return () => window.removeEventListener('beforeunload', h);
  }, [dirty]);

  const changes: LocalChange[] = Object.keys(formState.dirtyFields).map((k) => ({
    field: fieldLabels[k] ?? k,
    value: String(JSON.stringify(form.getValues(k as Path<TValues>)) ?? ''),
  }));

  const actions = !readOnly && (
    <Group justify="flex-end" gap="sm">
      {onCancel && (
        <Button variant="default" onClick={onCancel} disabled={isSubmitting}>
          {t('actions.cancel')}
        </Button>
      )}
      <Button type="submit" loading={isSubmitting} disabled={layout === 'page' && !isDirty}>
        {submitLabel ?? t('actions.save')}
      </Button>
    </Group>
  );

  return (
    <FormProvider {...form}>
      <ReadOnlyContext.Provider value={readOnly}>
      <form onSubmit={(e) => { e.preventDefault(); void submit(e); }} noValidate aria-label={t('form.label')}>
        <Stack gap="md">
          {showSummary && (
            <Alert ref={summaryRef} tabIndex={-1} color="red" role="alert" title={flat.length > 0 ? t('form.errorCount', { count: flat.length }) : t('errors.saveFailed')}>
              {formError && <Text size="sm">{formError}</Text>}
              <List size="sm">
                {flat.map((f) => (
                  <List.Item key={f.name}>
                    <Anchor component="button" type="button" size="sm" onClick={() => setFocus(f.name as Path<TValues>)}>
                      {fieldLabels[f.name] ?? f.name}: {f.message.startsWith('validation.') ? t(f.message) : f.message}
                    </Anchor>
                  </List.Item>
                ))}
              </List>
            </Alert>
          )}
          {!readOnly && <Text size="xs" c="dimmed">{t('form.requiredLegend')}</Text>}
          {typeof children === 'function' ? children(form) : children}
          {layout === 'inline' && actions}
          {layout === 'page' && !readOnly && isDirty && (
            <Paper p="sm" style={{ position: 'sticky', bottom: 0, zIndex: 'var(--erp-z-sticky)' as unknown as number, boxShadow: 'var(--erp-sh-md)' }} aria-label={t('form.actionBar')}>
              <Group justify="space-between">
                <Text size="sm" c="dimmed">{t('form.unsaved')}</Text>
                {actions}
              </Group>
            </Paper>
          )}
        </Stack>
      </form>
      </ReadOnlyContext.Provider>
      <ConflictDialog
        opened={conflict}
        changes={changes}
        onCancel={() => setConflict(false)}
        onReload={() => { setConflict(false); onReload?.(); }}
      />
      <ConfirmDialog
        opened={blocker.state === 'blocked'}
        title={t('form.leaveTitle')}
        message={t('form.leaveMessage')}
        confirmLabel={t('form.leave')}
        danger
        onConfirm={() => blocker.proceed?.()}
        onClose={() => blocker.reset?.()}
      />
    </FormProvider>
  );
}
