import { useState } from 'react';
import { Alert, Anchor, Button, Stack, TextInput } from '@mantine/core';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { Controller, useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { authApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { AuthLayout } from './AuthLayout';

const schema = z.object({ email: z.string().min(1, 'validation.required').pipe(z.email('validation.email')) });

export function ForgotPasswordPage() {
  const { t } = useTranslation('auth');
  const { t: tc } = useTranslation();
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { control, handleSubmit, formState: { isSubmitting } } = useForm({ resolver: zodResolver(schema), defaultValues: { email: '' } });

  const onSubmit = handleSubmit(async ({ email }) => {
    setError(null);
    try {
      await authApi.forgot(email.trim());
      setSent(true);
    } catch (e) {
      if (isApiError(e) && e.code === 'TOO_MANY_ATTEMPTS') setError(t('login.tooMany'));
      else setError(tc('errors.generic'));
    }
  });

  return (
    <AuthLayout title={t('forgot.title')}>
      {sent ? (
        <Alert color="green" role="status">{t('forgot.sent')}</Alert>
      ) : (
        <form onSubmit={(e) => void onSubmit(e)} noValidate>
          <Stack gap="md">
            {error && <Alert color="red" role="alert">{error}</Alert>}
            <Controller name="email" control={control} render={({ field, fieldState }) => (
              <TextInput {...field} type="email" label={t('login.email')} autoComplete="email" withAsterisk error={fieldState.error?.message ? tc(fieldState.error.message) : undefined} />
            )} />
            <Button type="submit" loading={isSubmitting}>{t('forgot.submit')}</Button>
          </Stack>
        </form>
      )}
      <Anchor component={Link} to="/login" size="sm">{t('forgot.back')}</Anchor>
    </AuthLayout>
  );
}
