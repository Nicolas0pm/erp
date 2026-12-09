import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react';
import { Button, Group, List, Modal, Stack, Text, TextInput } from '@mantine/core';
import { useTranslation } from 'react-i18next';

export interface ConfirmOptions {
  title: string;
  message?: ReactNode;
  /** Consecuencias específicas de la acción (lista). */
  consequences?: string[];
  confirmLabel?: string;
  /** Acción destructiva: botón de peligro y foco inicial en Cancelar. */
  danger?: boolean;
  /** Obliga a escribir esta palabra para habilitar el botón (borrados de gran efecto). */
  typeToConfirm?: string;
}

export interface ConfirmDialogProps extends ConfirmOptions {
  opened: boolean;
  loading?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

export function ConfirmDialog({
  opened, title, message, consequences, confirmLabel, danger, typeToConfirm, loading, onConfirm, onClose,
}: ConfirmDialogProps) {
  const { t } = useTranslation();
  const [typed, setTyped] = useState('');
  const blocked = typeToConfirm !== undefined && typed !== typeToConfirm;
  return (
    <Modal opened={opened} onClose={loading ? () => undefined : onClose} title={title} closeOnEscape={!loading} transitionProps={{ duration: 0 }}>
      <Stack gap="md">
        {message && <Text size="sm">{message}</Text>}
        {consequences && consequences.length > 0 && (
          <List size="sm" spacing={4}>
            {consequences.map((c) => (
              <List.Item key={c}>{c}</List.Item>
            ))}
          </List>
        )}
        {typeToConfirm !== undefined && (
          <TextInput label={t('confirm.typeToConfirm', { word: typeToConfirm })} value={typed} onChange={(e) => setTyped(e.currentTarget.value)} autoComplete="off" />
        )}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={onClose} disabled={loading} data-autofocus={danger ? true : undefined}>
            {t('actions.cancel')}
          </Button>
          <Button
            color={danger ? 'red' : undefined}
            styles={danger ? { root: { background: 'var(--erp-danger-solid)', color: 'var(--erp-text-on-primary)' } } : undefined}
            onClick={onConfirm}
            loading={loading}
            disabled={blocked}
            data-autofocus={danger ? undefined : true}
          >
            {confirmLabel ?? t('actions.confirm')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}

type ConfirmFn = (opts: ConfirmOptions) => Promise<boolean>;
const ConfirmContext = createContext<ConfirmFn | null>(null);

/** Proveedor de `useConfirm()`: `if (await confirm({...})) { ... }`. */
export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<ConfirmOptions | null>(null);
  const resolver = useRef<((v: boolean) => void) | null>(null);

  const confirm = useCallback<ConfirmFn>((opts) => {
    setState(opts);
    return new Promise<boolean>((resolve) => {
      resolver.current = resolve;
    });
  }, []);
  const settle = (v: boolean) => {
    resolver.current?.(v);
    resolver.current = null;
    setState(null);
  };
  const value = useMemo(() => confirm, [confirm]);
  return (
    <ConfirmContext.Provider value={value}>
      {children}
      {state && <ConfirmDialog key={state.title} opened {...state} onConfirm={() => settle(true)} onClose={() => settle(false)} />}
    </ConfirmContext.Provider>
  );
}

export function useConfirm(): ConfirmFn {
  const c = useContext(ConfirmContext);
  if (!c) throw new Error('useConfirm fuera de ConfirmProvider');
  return c;
}
