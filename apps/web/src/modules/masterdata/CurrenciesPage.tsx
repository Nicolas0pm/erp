import { Switch } from '@mantine/core';
import { useQueryClient } from '@tanstack/react-query';
import { notifications } from '@mantine/notifications';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { currenciesApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import type { CurrencyOut } from '@/api/types';
import { useSession } from '@/app/session-context';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { localPage } from '@/shared/lib/localList';
import { errorMessage } from '@/shared/lib/errors';

export function CurrenciesPage() {
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const { me } = useSession();
  const qc = useQueryClient();
  const canEdit = can('masterdata.currency.edit');

  const setEnabled = async (c: CurrencyOut, enabled: boolean) => {
    try {
      await currenciesApi.setEnabled(c.code, enabled);
      await qc.invalidateQueries({ queryKey: ['master-currencies'] });
      await qc.invalidateQueries({ queryKey: ['lookups'] });
    } catch (e) {
      notifications.show({ color: 'red', message: isApiError(e) && e.code === 'BASE_CURRENCY' ? t('currencies.baseLocked') : errorMessage(tc, e) });
      await qc.invalidateQueries({ queryKey: ['master-currencies'] });
    }
  };

  const columns: DataTableColumn<CurrencyOut>[] = [
    { id: 'code', header: t('currencies.code'), meta: { sortKey: 'code' }, cell: ({ row }) => <Link to={`/masters/currencies/${row.original.code}`}>{row.original.code}</Link> },
    { id: 'name', header: t('currencies.name'), meta: { sortKey: 'name' }, cell: ({ row }) => row.original.name },
    { id: 'symbol', header: t('currencies.symbol'), cell: ({ row }) => row.original.symbol },
    { id: 'decimals', header: t('currencies.decimals'), meta: { type: 'qty' }, cell: ({ row }) => row.original.decimals },
    {
      id: 'enabled', header: t('currencies.enabled'),
      cell: ({ row }) => (
        <Switch
          checked={row.original.enabled}
          disabled={!canEdit || row.original.code === me.active_company.base_currency}
          onChange={(e) => void setEnabled(row.original, e.currentTarget.checked)}
          aria-label={t('currencies.enableFor', { code: row.original.code })}
          label={row.original.code === me.active_company.base_currency ? t('currencies.base') : undefined}
        />
      ),
    },
  ];
  return (
    <>
      <PageHeader title={t('currencies.title')} description={t('currencies.description')} breadcrumbs={[{ label: tc('nav.groups.masters') }, { label: t('currencies.title') }]} />
      <DataTable<CurrencyOut>
        queryKey="master-currencies"
        caption={t('currencies.title')}
        columns={columns}
        getRowId={(c) => c.code}
        fetcher={async (p) => localPage(await currenciesApi.list(), p, {
          searchText: (c) => `${c.code} ${c.name}`, sorters: { code: (c) => c.code, name: (c) => c.name },
          filters: { enabled: (c, v) => String(c.enabled) === v },
        })}
        filters={[{ key: 'enabled', label: t('currencies.enabled'), type: 'select', default: 'true', options: [{ value: 'true', label: tc('common.yes') }, { value: 'false', label: tc('common.no') }] }]}
        rowHref={(c) => `/masters/currencies/${c.code}`}
      />
    </>
  );
}
