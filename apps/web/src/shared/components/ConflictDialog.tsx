import { useState } from 'react';
import { Button, Code, Group, List, Modal, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

export interface LocalChange {
  field: string;
  value: string;
}

export interface ConflictDialogProps {
  opened: boolean;
  /** Descarta los cambios locales y recarga el recurso. */
  onReload: () => void;
  /** Permanece en el formulario con los cambios (guardado deshabilitado). */
  onCancel: () => void;
  changes?: LocalChange[];
}

/** 409 VERSION_CONFLICT: nunca sobrescribe automáticamente. */
export function ConflictDialog({ opened, onReload, onCancel, changes = [] }: ConflictDialogProps) {
  const { t } = useTranslation();
  const [showChanges, setShowChanges] = useState(false);
  return (
    <Modal opened={opened} onClose={onCancel} title={t('conflict.title')} transitionProps={{ duration: 0 }}>
      <Stack gap="md">
        <Text size="sm">{t('conflict.message')}</Text>
        {showChanges && (
          <List size="sm" spacing={4} aria-label={t('conflict.myChanges')}>
            {changes.length === 0 && <List.Item>{t('conflict.noChanges')}</List.Item>}
            {changes.map((c) => (
              <List.Item key={c.field}>
                <Code>{c.field}</Code>: {c.value}
              </List.Item>
            ))}
          </List>
        )}
        <Group justify="flex-end" gap="sm">
          <Button variant="subtle" onClick={() => setShowChanges((v) => !v)}>
            {t('conflict.viewChanges')}
          </Button>
          <Button variant="default" onClick={onCancel}>{t('actions.cancel')}</Button>
          <Button onClick={onReload} data-autofocus>{t('conflict.reload')}</Button>
        </Group>
      </Stack>
    </Modal>
  );
}
