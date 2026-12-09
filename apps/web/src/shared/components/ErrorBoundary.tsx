import { Component, type ErrorInfo, type ReactNode } from 'react';
import { Alert, Button, Stack } from '@mantine/core';
import i18n from '@/i18n';

interface State {
  error: Error | null;
}

export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null };
  static getDerivedStateFromError(error: Error): State {
    return { error };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Error de interfaz no controlado', error, info.componentStack);
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <Alert color="red" role="alert" title={i18n.t('errors.uiCrash')} m="md">
        <Stack gap="sm" align="flex-start">
          {i18n.t('errors.uiCrashHint')}
          <Button variant="default" onClick={() => window.location.reload()}>
            {i18n.t('actions.reload')}
          </Button>
        </Stack>
      </Alert>
    );
  }
}
