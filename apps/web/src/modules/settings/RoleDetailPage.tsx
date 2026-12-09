import { Alert, Button, Group, Select, Stack } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Controller } from 'react-hook-form';
import { useNavigate, useParams, useSearchParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import { rolesApi } from '@/api/endpoints';
import type { RoleOut } from '@/api/types';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { MasterForm } from '@/shared/components/MasterForm';
import { PageHeader } from '@/shared/components/PageHeader';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { ErrorState, FormSkeleton } from '@/shared/components/states';
import { TextField, TextareaField } from '@/shared/components/fields';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { blankToUndef, requiredText } from '@/shared/lib/forms';
import { PermissionMatrix } from './PermissionMatrix';
import { diffPermissions } from './permissionMatrix';

const schema = z.object({
  name: requiredText(100),
  description: z.string().max(500, 'validation.tooLong'),
  copy_from_role_id: z.string(),
  permission_codes: z.array(z.string()),
});
type Values = z.infer<typeof schema>;

export function RoleDetailPage() {
  const { id } = useParams();
  const isNew = id === undefined;
  const [sp] = useSearchParams();
  const copyId = sp.get('copy');
  const { t } = useTranslation('settings');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { can } = usePermissions();

  const catalog = useQuery({ queryKey: ['permissions'], queryFn: rolesApi.permissions, staleTime: 5 * 60_000 });
  const roles = useQuery({ queryKey: ['roles', 'all'], queryFn: rolesApi.list, enabled: isNew });
  const role = useQuery({ queryKey: ['roles', id], queryFn: () => rolesApi.get(id as string), enabled: !isNew });
  const source = useQuery({ queryKey: ['roles', copyId], queryFn: () => rolesApi.get(copyId as string), enabled: isNew && Boolean(copyId) });

  const loading = catalog.isLoading || role.isLoading || (isNew && Boolean(copyId) && source.isLoading);
  const err = catalog.error ?? role.error ?? source.error;
  if (loading) return <FormSkeleton />;
  if (err) return <ErrorState error={err} onRetry={() => { void catalog.refetch(); void role.refetch(); }} />;

  const current: RoleOut | undefined = role.data;
  const readOnly = isNew ? !can('core.role.create') : !can('core.role.edit') || Boolean(current?.is_system);
  const defaults: Values = {
    name: isNew ? (source.data ? t('roles.copyName', { name: source.data.name }) : '') : (current?.name ?? ''),
    description: (isNew ? source.data?.description : current?.description) ?? '',
    copy_from_role_id: copyId ?? '',
    permission_codes: (isNew ? source.data?.permission_codes : current?.permission_codes) ?? [],
  };

  /** Devuelve false si el usuario cancela la confirmación (el formulario sigue con cambios). */
  const save = async (v: Values): Promise<boolean> => {
    if (isNew) {
      const created = await rolesApi.create({
        name: v.name.trim(), description: blankToUndef(v.description), permission_codes: v.permission_codes,
        copy_from_role_id: v.copy_from_role_id || undefined,
      });
      await qc.invalidateQueries({ queryKey: ['roles'] });
      notifications.show({ color: 'green', message: t('roles.saved') });
      void navigate(`/settings/roles/${created.id}`, { replace: true });
      return true;
    }
    if (!current) return false;
    const { added, removed } = diffPermissions(current.permission_codes, v.permission_codes);
    if ((added.length > 0 || removed.length > 0) && current.user_count > 0) {
      const ok = await confirm({
        title: t('roles.confirmTitle'),
        message: t('roles.confirmDiff', { added: added.length, removed: removed.length }),
        consequences: [t('roles.confirmUsers', { count: current.user_count })],
        confirmLabel: tc('actions.save'),
      });
      if (!ok) return false;
    }
    await rolesApi.update(current.id, { version: current.version, name: v.name.trim(), description: v.description.trim(), permission_codes: v.permission_codes });
    await qc.invalidateQueries({ queryKey: ['roles'] });
    notifications.show({ color: 'green', message: t('roles.saved') });
    return true;
  };

  return (
    <>
      <PageHeader
        title={isNew ? t('roles.new') : (current?.name ?? '')}
        breadcrumbs={[{ label: t('roles.title'), to: '/settings/roles' }, { label: isNew ? t('roles.new') : (current?.name ?? '') }]}
        badges={current ? <StatusBadge code={current.is_system ? 'system' : 'custom'} label={current.is_system ? t('roles.system') : t('roles.custom')} /> : undefined}
        actions={current && can('core.role.create') ? <Button variant="default" onClick={() => void navigate(`/settings/roles/new?copy=${current.id}`)}>{t('roles.copy')}</Button> : undefined}
      />
      {current?.is_system && <Alert color="blue" mb="md" role="status">{t('roles.systemHint')}</Alert>}
      {current && current.user_count > 0 && <Alert color="yellow" mb="md" role="status">{t('roles.usersHint', { count: current.user_count })}</Alert>}
      <MasterForm<Values>
        key={`${id ?? 'new'}-${current?.version ?? 0}-${source.data?.id ?? ''}`}
        schema={schema}
        defaultValues={defaults}
        readOnly={readOnly}
        fieldLabels={{ name: t('roles.name'), description: t('roles.description') }}
        onReload={() => void role.refetch()}
        onSubmit={save}
      >
        <Stack gap="md">
          <Group grow align="flex-start">
            <TextField<Values> name="name" label={t('roles.name')} required />
            <TextareaField<Values> name="description" label={t('roles.description')} />
          </Group>
          {isNew && (roles.data?.length ?? 0) > 0 && (
            <Select
              label={t('roles.startFrom')}
              description={t('roles.startFromHint')}
              clearable
              allowDeselect
              data={(roles.data ?? []).map((r) => ({ value: r.id, label: r.name }))}
              value={copyId}
              onChange={(v) => void navigate(v ? `/settings/roles/new?copy=${v}` : '/settings/roles/new', { replace: true })}
            />
          )}
          <Controller<Values, 'permission_codes'>
            name="permission_codes"
            render={({ field }) => <PermissionMatrix catalog={catalog.data ?? []} value={field.value} onChange={field.onChange} readOnly={readOnly} />}
          />
        </Stack>
      </MasterForm>
    </>
  );
}
