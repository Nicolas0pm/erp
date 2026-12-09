import { Code, Group, Modal, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';

const KEYS: [string, string][] = [
  ['Ctrl + K', 'hotkeys.palette'],
  ['?', 'hotkeys.help'],
  ['/', 'hotkeys.search'],
  ['Ctrl + S', 'hotkeys.save'],
  ['↑ ↓', 'hotkeys.rows'],
  ['Enter', 'hotkeys.open'],
  ['Espacio', 'hotkeys.select'],
  ['Alt + ← →', 'hotkeys.pages'],
  ['Esc', 'hotkeys.escape'],
  ['T  +  -', 'hotkeys.dates'],
];

export function HotkeysHelp({ opened, onClose }: { opened: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  return (
    <Modal opened={opened} onClose={onClose} title={t('hotkeys.title')} transitionProps={{ duration: 0 }}>
      <Stack gap="xs">
        {KEYS.map(([k, label]) => (
          <Group key={k} justify="space-between" wrap="nowrap">
            <Text>{t(label)}</Text>
            <Code>{k}</Code>
          </Group>
        ))}
      </Stack>
    </Modal>
  );
}
