import { List, Stack, Text } from '@mantine/core';
import { IconCheck, IconCircle } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { checkPassword } from './passwordRules';

export function PasswordRequirements({ value }: { value: string }) {
  const { t } = useTranslation('auth');
  const c = checkPassword(value);
  return (
    <Stack gap={2}>
      <Text size="xs" c="dimmed">{t('password.requirements')}</Text>
      <List size="xs" spacing={2} listStyleType="none" aria-live="polite">
        <List.Item icon={c.minLength ? <IconCheck size={14} color="var(--erp-success)" aria-hidden /> : <IconCircle size={14} aria-hidden />}>
          {t('password.minLength', { count: 10 })}
          <span className="visually-hidden"> {c.minLength ? t('password.met') : t('password.notMet')}</span>
        </List.Item>
      </List>
    </Stack>
  );
}

