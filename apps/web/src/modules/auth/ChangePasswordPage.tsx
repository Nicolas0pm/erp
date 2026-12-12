import { Button, PasswordInput, Stack } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { zodResolver } from '@hookform/resolvers/zod';
import { Controller, useForm, useWatch } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import { authApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { ForbiddenPage } from '@/app/ErrorPages';
import { useReadOnly } from '@/shared/hooks/useReadOnly';
import { PageHeader } from '@/shared/components/PageHeader';
import { PasswordRequirements } from './PasswordFields';
import { MIN_PASSWORD_LENGTH } from './passwordRules';

const schema = z
  .object({
    current: z.string().min(1, 'validation.required'),
    password: z.string().min(MIN_PASSWORD_LENGTH, 'validation.passwordMin'),
    repeat: z.string().min(1, 'validation.required'),
  })
  .refine((v) => v.password === v.repeat, { path: ['repeat'], message: 'validation.passwordMismatch' });

export function ChangePasswordPage() {
  const readOnly = useReadOnly();
  const { t } = useTranslation('auth');
  const { t: tc } = useTranslation();
  const { control, handleSubmit, reset, setError, formState: { isSubmitting } } = useForm({ resolver: zodResolver(schema), defaultValues: { current: '', password: '', repeat: '' } });
  const pw = useWatch({ control, name: 'password' });
  const msg = (m?: string) => (m ? tc(m) : undefined);
  if (readOnly) return <ForbiddenPage />;

  const onSubmit = handleSubmit(async (v) => {
    try {
      await authApi.changePassword(v.current, v.password);
      notifications.show({ color: 'green', message: t('change.done') });
      reset();
    } catch (e) {
      if (isApiError(e) && e.code === 'WRONG_PASSWORD') setError('current', { message: tc('errors.codes.WRONG_PASSWORD') });
      else if (isApiError(e) && e.code === 'PASSWORD_TOO_WEAK') setError('password', { message: tc('errors.codes.PASSWORD_TOO_WEAK') });
      else notifications.show({ color: 'red', message: tc('errors.generic') });
    }
  });

  return (
    <>
      <PageHeader title={t('change.title')} description={t('change.hint')} />
      <form onSubmit={(e) => void onSubmit(e)} noValidate style={{ maxWidth: 420 }}>
        <Stack gap="md">
          <Controller name="current" control={control} render={({ field, fieldState }) => (
            <PasswordInput {...field} label={t('password.current')} autoComplete="current-password" withAsterisk error={msg(fieldState.error?.message)} />
          )} />
          <Controller name="password" control={control} render={({ field, fieldState }) => (
            <PasswordInput {...field} label={t('password.new')} autoComplete="new-password" withAsterisk error={msg(fieldState.error?.message)} />
          )} />
          <PasswordRequirements value={pw} />
          <Controller name="repeat" control={control} render={({ field, fieldState }) => (
            <PasswordInput {...field} label={t('password.repeat')} autoComplete="new-password" withAsterisk error={msg(fieldState.error?.message)} />
          )} />
          <Button type="submit" loading={isSubmitting} w="fit-content">{t('change.submit')}</Button>
        </Stack>
      </form>
    </>
  );
}
