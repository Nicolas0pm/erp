import { useState } from 'react';
import { Alert, Anchor, Button, PasswordInput, Stack } from '@mantine/core';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { Controller, useForm, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { notifications } from '@mantine/notifications';
import { authApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { AuthLayout } from './AuthLayout';
import { PasswordRequirements } from './PasswordFields';
import { MIN_PASSWORD_LENGTH } from './passwordRules';

const schema = z
  .object({
    password: z.string().min(MIN_PASSWORD_LENGTH, 'validation.passwordMin'),
    repeat: z.string().min(1, 'validation.required'),
  })
  .refine((v) => v.password === v.repeat, { path: ['repeat'], message: 'validation.passwordMismatch' });

export function ResetPasswordPage() {
  const { t } = useTranslation('auth');
  const { t: tc } = useTranslation();
  const [sp] = useSearchParams();
  const token = sp.get('token') ?? '';
  const navigate = useNavigate();
  const [error, setError] = useState<{ text: string; expiredToken: boolean } | null>(null);
  const { control, handleSubmit, formState: { isSubmitting } } = useForm({ resolver: zodResolver(schema), defaultValues: { password: '', repeat: '' } });

  const pw = useWatch({ control, name: 'password' });
  const onSubmit = handleSubmit(async (v) => {
    setError(null);
    try {
      await authApi.reset(token, v.password);
      notifications.show({ color: 'green', message: t('reset.done') });
      void navigate('/login', { replace: true });
    } catch (e) {
      if (isApiError(e) && e.code === 'TOKEN_INVALID_OR_EXPIRED') setError({ text: t('reset.tokenInvalid'), expiredToken: true });
      else if (isApiError(e) && e.code === 'PASSWORD_TOO_WEAK') setError({ text: tc('errors.codes.PASSWORD_TOO_WEAK'), expiredToken: false });
      else setError({ text: tc('errors.generic'), expiredToken: false });
    }
  });

  if (!token) {
    return (
      <AuthLayout title={t('reset.title')}>
        <Alert color="red" role="alert">{t('reset.tokenInvalid')}</Alert>
        <Anchor component={Link} to="/forgot-password">{t('reset.requestAnother')}</Anchor>
      </AuthLayout>
    );
  }
  return (
    <AuthLayout title={t('reset.title')}>
      <form onSubmit={(e) => void onSubmit(e)} noValidate>
        <Stack gap="md">
          {error && (
            <Alert color="red" role="alert">
              {error.text} {error.expiredToken && <Anchor component={Link} to="/forgot-password">{t('reset.requestAnother')}</Anchor>}
            </Alert>
          )}
          <Controller name="password" control={control} render={({ field, fieldState }) => (
            <PasswordInput {...field} label={t('password.new')} autoComplete="new-password" withAsterisk error={fieldState.error?.message ? tc(fieldState.error.message) : undefined} />
          )} />
          <PasswordRequirements value={pw} />
          <Controller name="repeat" control={control} render={({ field, fieldState }) => (
            <PasswordInput {...field} label={t('password.repeat')} autoComplete="new-password" withAsterisk error={fieldState.error?.message ? tc(fieldState.error.message) : undefined} />
          )} />
          <Button type="submit" loading={isSubmitting}>{t('reset.submit')}</Button>
        </Stack>
      </form>
    </AuthLayout>
  );
}
