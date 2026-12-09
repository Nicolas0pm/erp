import { useState } from 'react';
import { Button, Group, Modal, Stack, Text, Textarea } from '@mantine/core';
import { useTranslation } from 'react-i18next';

export interface ReasonDialogProps {
  opened: boolean;
  title: string;
  message?: string;
  confirmLabel: string;
  danger?: boolean;
  minLength?: number;
  loading?: boolean;
  onConfirm: (reason: string) => void;
  onClose: () => void;
}

/** Diálogo con motivo obligatorio (anular, dar por recibida, anular pago...). */
export function ReasonDialog({ opened, title, message, confirmLabel, danger, minLength = 3, loading, onConfirm, onClose }: ReasonDialogProps) {
  const { t } = useTranslation('docs');
  const { t: tc } = useTranslation();
  const [reason, setReason] = useState('');
  const valid = reason.trim().length >= minLength;
  return (
    <Modal opened={opened} onClose={onClose} title={title} closeOnClickOutside={false}>
      <Stack gap="md">
        {message && <Text size="sm">{message}</Text>}
        <Textarea
          label={t('reason.label')}
          description={t('reason.hint', { min: minLength })}
          value={reason}
          onChange={(e) => setReason(e.currentTarget.value)}
          withAsterisk
          data-autofocus
          autosize
          minRows={2}
        />
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} disabled={loading}>{tc('actions.cancel')}</Button>
          <Button color={danger ? 'red' : undefined} disabled={!valid} loading={loading} onClick={() => onConfirm(reason.trim())}>{confirmLabel}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
