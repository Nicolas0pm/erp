import { useState } from 'react';
import { Alert, Button, CopyButton, Group, Menu, Modal, Paper, Stack, Switch, Table, Text, Title, Code, MultiSelect, ActionIcon } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconDots } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import { rolesApi, usersApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import type { UserOut } from '@/api/types';
import { useSession } from '@/app/session-context';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { MasterForm } from '@/shared/components/MasterForm';
import { PageHeader } from '@/shared/components/PageHeader';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { ErrorState, FormSkeleton } from '@/shared/components/states';
import { TextField } from '@/shared/components/fields';
import { DateText } from '@/shared/components/ValueText';
import { Controller } from 'react-hook-form';
import { useActionMutation } from '@/shared/hooks/useActionMutation';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { errorMessage } from '@/shared/lib/errors';
import { optionalText, requiredText } from '@/shared/lib/forms';
import { userStatus } from './UsersPage';

const baseSchema = z.object({
  name: requiredText(120),
  email: z.string().trim().min(1, 'validation.required').pipe(z.email('validation.email')),
  password: optionalText(200),
  role_ids: z.array(z.string()),
  is_default: z.boolean(),
});
const createSchema = baseSchema.refine((v) => v.password === '' || v.password.length >= 10, { path: ['password'], message: 'validation.passwordMin' });
type Values = z.infer<typeof baseSchema>;

export function UserDetailPage() {
  const { id } = useParams();
  const isNew = id === undefined;
  const { t } = useTranslation('settings');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { me } = useSession();
  const { can } = usePermissions();
  const [resetUrl, setResetUrl] = useState<string | null>(null);

  const user = useQuery({ queryKey: ['users', id], queryFn: () => usersApi.get(id as string), enabled: !isNew });
  const roles = useQuery({ queryKey: ['roles', 'all'], queryFn: rolesApi.list, enabled: can('core.role.view') });
  const reloadAll = async () => { await qc.invalidateQueries({ queryKey: ['users'] }); };

  const toggleActive = useActionMutation({
    mutationFn: (u: UserOut) => (u.is_active ? usersApi.deactivate(u.id, u.version) : usersApi.activate(u.id, u.version)),
    invalidate: ['users'],
    successMessage: tc('actions.saved'),
  });
  const unlock = useActionMutation({ mutationFn: (u: UserOut) => usersApi.unlock(u.id), invalidate: ['users'], successMessage: t('users.unlocked') });
  const reset = useActionMutation({
    mutationFn: ({ u, send }: { u: UserOut; send: boolean }) => usersApi.passwordReset(u.id, send),
    onSuccess: (r) => { if (r.reset_url) setResetUrl(r.reset_url); else notifications.show({ color: 'green', message: t('users.resetSent') }); },
  });

  if (!isNew && user.isLoading) return <FormSkeleton />;
  if (!isNew && user.isError) return <ErrorState error={user.error} onRetry={() => void user.refetch()} />;

  const u = user.data;
  const companyId = me.active_company.id;
  const mine = u?.assignments.find((a) => a.company_id === companyId);
  const others = (u?.assignments ?? []).filter((a) => a.company_id !== companyId);
  const readOnly = isNew ? !can('core.user.create') : !can('core.user.edit');
  const rolesEditable = can('core.role.edit') && !readOnly;
  const isSelf = u?.id === me.user.id;
  const defaults: Values = {
    name: u?.name ?? '', email: u?.email ?? '', password: '',
    role_ids: mine?.roles.map((r) => r.id) ?? [], is_default: mine?.is_default ?? isNew,
  };

  const save = async (v: Values) => {
    const assignment = { company_id: companyId, role_ids: v.role_ids, is_default: v.is_default };
    if (isNew) {
      const created = await usersApi.create({
        email: v.email.trim(), name: v.name.trim(), password: v.password || undefined, assignments: [assignment],
      });
      await reloadAll();
      notifications.show({ color: 'green', message: t('users.created') });
      void navigate(`/settings/users/${created.id}`, { replace: true });
      return;
    }
    if (!u) return;
    let version = u.version;
    if (v.name.trim() !== u.name || v.email.trim() !== u.email) {
      const updated = await usersApi.update(u.id, { version, name: v.name.trim(), email: v.email.trim() });
      version = updated.version;
    }
    const sameRoles = JSON.stringify([...v.role_ids].sort()) === JSON.stringify((mine?.roles.map((r) => r.id) ?? []).sort());
    if (rolesEditable && (!sameRoles || v.is_default !== (mine?.is_default ?? false))) {
      await usersApi.setRoles(u.id, [
        ...others.map((a) => ({ company_id: a.company_id, role_ids: a.roles.map((r) => r.id), is_default: a.is_default })),
        assignment,
      ]);
    }
    await reloadAll();
    notifications.show({ color: 'green', message: tc('actions.saved') });
  };

  const onDelete = async () => {
    if (!u) return;
    if (!(await confirm({ title: t('users.deleteTitle'), message: t('users.deleteMessage', { name: u.name }), confirmLabel: tc('actions.delete'), danger: true }))) return;
    try {
      await usersApi.remove(u.id);
      await reloadAll();
      void navigate('/settings/users', { replace: true });
    } catch (e) {
      if (isApiError(e) && e.code === 'HAS_DEPENDENCIES') {
        if (await confirm({ title: t('users.hasDeps'), message: t('users.hasDepsMessage'), confirmLabel: t('users.deactivate') })) toggleActive.mutate(u);
      } else notifications.show({ color: 'red', message: errorMessage(tc, e) });
    }
  };

  const status = u ? userStatus(u) : undefined;
  return (
    <>
      <PageHeader
        title={isNew ? t('users.new') : (u?.name ?? '')}
        description={u?.email}
        breadcrumbs={[{ label: t('users.title'), to: '/settings/users' }, { label: isNew ? t('users.new') : (u?.name ?? '') }]}
        badges={status ? <StatusBadge code={status} label={t(`users.statuses.${status}`)} /> : undefined}
        actions={
          u && can('core.user.edit') ? (
            <Menu position="bottom-end">
              <Menu.Target><ActionIcon aria-label={tc('table.rowMenu')} size="lg"><IconDots size={20} /></ActionIcon></Menu.Target>
              <Menu.Dropdown>
                <Menu.Item onClick={async () => { const send = await confirm({ title: t('users.resetTitle'), message: t('users.resetMessage'), confirmLabel: t('users.resetSend'), consequences: [t('users.resetOr')] }); reset.mutate({ u, send }); }}>{t('users.resetPassword')}</Menu.Item>
                {status === 'locked' && <Menu.Item onClick={() => unlock.mutate(u)}>{t('users.unlock')}</Menu.Item>}
                {!isSelf && (
                  <Menu.Item
                    onClick={async () => {
                      if (u.is_active && !(await confirm({ title: t('users.deactivateTitle'), message: t('users.deactivateMessage'), confirmLabel: t('users.deactivate'), danger: true }))) return;
                      toggleActive.mutate(u);
                    }}
                  >
                    {u.is_active ? t('users.deactivate') : t('users.activate')}
                  </Menu.Item>
                )}
                {!isSelf && <Menu.Item color="red" onClick={() => void onDelete()}>{tc('actions.delete')}</Menu.Item>}
              </Menu.Dropdown>
            </Menu>
          ) : undefined
        }
      />
      <Stack gap="md">
        <MasterForm<Values>
          key={`${id ?? 'new'}-${u?.version ?? 0}`}
          schema={isNew ? createSchema : baseSchema}
          defaultValues={defaults}
          readOnly={readOnly}
          fieldLabels={{ name: t('users.name'), email: t('users.email'), password: t('users.password') }}
          onReload={() => void user.refetch()}
          onSubmit={save}
        >
          <Stack gap="md">
            <Paper p="md" component="section" aria-labelledby="u-data">
              <Title order={2} id="u-data" mb="sm">{t('users.data')}</Title>
              <Group grow align="flex-start">
                <TextField<Values> name="name" label={t('users.name')} required />
                <TextField<Values> name="email" label={t('users.email')} required type="email" autoComplete="off" />
              </Group>
              {isNew && <TextField<Values> name="password" label={t('users.password')} description={t('users.passwordHint')} type="password" autoComplete="new-password" mt="sm" />}
            </Paper>
            <Paper p="md" component="section" aria-labelledby="u-roles">
              <Title order={2} id="u-roles" mb="sm">{t('users.access')}</Title>
              <Table aria-label={t('users.access')}>
                <Table.Thead><Table.Tr><Table.Th scope="col">{t('users.company')}</Table.Th><Table.Th scope="col">{t('users.roles')}</Table.Th><Table.Th scope="col">{t('users.default')}</Table.Th></Table.Tr></Table.Thead>
                <Table.Tbody>
                  <Table.Tr>
                    <Table.Td>{me.active_company.name}</Table.Td>
                    <Table.Td>
                      <Controller<Values, 'role_ids'> name="role_ids" render={({ field }) => (
                        <MultiSelect aria-label={t('users.roles')} data={(roles.data ?? []).map((r) => ({ value: r.id, label: r.name }))} value={field.value} onChange={field.onChange} readOnly={!rolesEditable} disabled={!roles.data} placeholder={t('users.addRole')} searchable />
                      )} />
                    </Table.Td>
                    <Table.Td>
                      <Controller<Values, 'is_default'> name="is_default" render={({ field }) => (
                        <Switch aria-label={t('users.default')} checked={field.value} onChange={(e) => field.onChange(e.currentTarget.checked)} disabled={!rolesEditable} />
                      )} />
                    </Table.Td>
                  </Table.Tr>
                  {others.map((a) => (
                    <Table.Tr key={a.company_id}>
                      <Table.Td>{a.company_name}</Table.Td>
                      <Table.Td>{a.roles.map((r) => r.name).join(', ')}</Table.Td>
                      <Table.Td>{a.is_default ? tc('common.yes') : ''}</Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
              {!can('core.role.edit') && !isNew && <Text size="xs" c="dimmed" mt="xs">{t('users.rolesNeedPermission')}</Text>}
            </Paper>
          </Stack>
        </MasterForm>
        {u && (
          <Paper p="md" component="section" aria-labelledby="u-sec">
            <Title order={2} id="u-sec" mb="sm">{t('users.security')}</Title>
            <Text size="sm">{t('users.lastLoginIs')}: <DateText value={u.last_login_at} withTime />{u.last_login_at ? '' : '—'}</Text>
            {status === 'locked' && <Alert color="yellow" mt="sm">{t('users.lockedUntil')} <DateText value={u.locked_until} withTime /></Alert>}
          </Paper>
        )}
      </Stack>
      <Modal opened={resetUrl !== null} onClose={() => setResetUrl(null)} title={t('users.resetUrlTitle')} transitionProps={{ duration: 0 }}>
        <Stack gap="md">
          <Alert color="yellow">{t('users.resetUrlOnce')}</Alert>
          <Code block style={{ wordBreak: 'break-all' }}>{resetUrl}</Code>
          <CopyButton value={resetUrl ?? ''}>{({ copied, copy }) => <Button onClick={copy}>{copied ? tc('actions.copied') : tc('actions.copy')}</Button>}</CopyButton>
        </Stack>
      </Modal>
    </>
  );
}
