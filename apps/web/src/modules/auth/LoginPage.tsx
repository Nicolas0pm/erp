import { useEffect, useState } from 'react';
import { Alert, Anchor, Button, PasswordInput, Stack, TextInput } from '@mantine/core';
import { useQueryClient } from '@tanstack/react-query';
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { Controller, useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { authApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import { ME_KEY, clearSessionExpired, useMeQuery, wasSessionExpired } from '@/app/session';
import { safeNext } from '@/shared/lib/session';
import { AuthLayout } from './AuthLayout';

const schema = z.object({
  email: z.string().min(1, 'validation.required').pipe(z.email('validation.email')),
  password: z.string().min(1, 'validation.required'),
});
type Values = z.infer<typeof schema>;

export function LoginPage() {
  const { t } = useTranslation('auth');
  const { t: tc } = useTranslation();
  const [sp] = useSearchParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const me = useMeQuery();
  const next = safeNext(sp.get('next'));
  const expired = sp.get('expired') === '1' || wasSessionExpired();
  const [alert, setAlert] = useState<{ color: 'red' | 'yellow'; text: string } | null>(null);
  const [lockedSeconds, setLockedSeconds] = useState(0);

  const { control, handleSubmit, setFocus, formState: { isSubmitting } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { email: '', password: '' },
  });
  useEffect(() => setFocus('email'), [setFocus]);
  useEffect(() => {
    if (lockedSeconds <= 0) return;
    const id = window.setTimeout(() => setLockedSeconds((s) => s - 1), 1000);
    return () => window.clearTimeout(id);
  }, [lockedSeconds]);

  const remainingSec = lockedSeconds;
  const locked = remainingSec > 0;

  if (me.data) return <Navigate to={next} replace />;

  const onSubmit = handleSubmit(async (v) => {
    setAlert(null);
    try {
      const data = await authApi.login(v.email.trim(), v.password);
      clearSessionExpired();
      qc.setQueryData(ME_KEY, data);
      void navigate(next, { replace: true });
    } catch (e) {
      if (!isApiError(e)) throw e;
      if (e.code === 'ACCOUNT_LOCKED') {
        const secs = e.retryAfter ?? 900;
        setLockedSeconds(secs);
        setAlert({ color: 'yellow', text: t('login.locked', { minutes: Math.ceil(secs / 60) }) });
      } else if (e.code === 'TOO_MANY_ATTEMPTS') setAlert({ color: 'yellow', text: t('login.tooMany') });
      else if (e.code === 'INVALID_CREDENTIALS' || e.status === 401) setAlert({ color: 'red', text: t('login.invalid') });
      else setAlert({ color: 'red', text: e.code === 'NETWORK_ERROR' ? tc('errors.network') : tc('errors.generic') });
    }
  });

  return (
    <AuthLayout title={t('login.title')}>
      {expired && !alert && <Alert color="blue" role="status">{t('login.expired')}</Alert>}
      {alert && <Alert color={alert.color} role="alert" tabIndex={-1} ref={(el) => el?.focus()}>{alert.text}</Alert>}
      <form onSubmit={(e) => void onSubmit(e)} noValidate>
        <Stack gap="md">
          <Controller name="email" control={control} render={({ field, fieldState }) => (
            <TextInput {...field} type="email" label={t('login.email')} autoComplete="username" withAsterisk error={fieldState.error?.message ? tc(fieldState.error.message) : undefined} />
          )} />
          <Controller name="password" control={control} render={({ field, fieldState }) => (
            <PasswordInput {...field} label={t('login.password')} autoComplete="current-password" withAsterisk error={fieldState.error?.message ? tc(fieldState.error.message) : undefined} />
          )} />
          <Button type="submit" loading={isSubmitting} disabled={locked} fullWidth>
            {locked ? t('login.retryIn', { seconds: remainingSec }) : t('login.submit')}
          </Button>
          <Anchor component={Link} to="/forgot-password" size="sm">{t('login.forgot')}</Anchor>
        </Stack>
      </form>
    </AuthLayout>
  );
}
