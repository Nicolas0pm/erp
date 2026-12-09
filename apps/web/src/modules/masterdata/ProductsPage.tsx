import { Button, Text } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { productsApi } from '@/api/endpoints';
import type { ProductListItem, ProductType } from '@/api/types';
import { DataTable, type DataTableColumn } from '@/shared/components/DataTable';
import { PageHeader } from '@/shared/components/PageHeader';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { Money } from '@/shared/components/ValueText';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { useCategoryOptions } from './lookups';

export const PRODUCT_TYPES: ProductType[] = ['storable', 'consumable', 'service'];

export function ProductsPage() {
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const { can } = usePermissions();
  const categories = useCategoryOptions();

  const columns: DataTableColumn<ProductListItem>[] = [
    { id: 'sku', header: t('products.sku'), meta: { sortKey: 'sku' }, cell: ({ row }) => <Text ff="monospace" size="sm">{row.original.sku}</Text> },
    { id: 'name', header: t('products.name'), meta: { sortKey: 'name', minWidth: 240 }, cell: ({ row }) => <Text fw={500} truncate title={row.original.name}>{row.original.name}</Text> },
    { id: 'type', header: t('products.type'), cell: ({ row }) => t(`products.types.${row.original.type}`) },
    { id: 'category', header: t('products.category'), cell: ({ row }) => row.original.category_name ?? '' },
    { id: 'uom', header: t('products.uom'), cell: ({ row }) => row.original.uom_code },
    { id: 'price', header: t('products.salePrice'), meta: { sortKey: 'sale_price', type: 'money' }, cell: ({ row }) => <Money value={row.original.sale_price} /> },
    { id: 'status', header: t('common.status'), cell: ({ row }) => <StatusBadge code={row.original.is_active ? 'active' : 'inactive'} /> },
  ];

  return (
    <>
      <PageHeader
        title={t('products.title')}
        breadcrumbs={[{ label: tc('nav.groups.masters') }, { label: t('products.title') }]}
        actions={can('masterdata.product.create') ? <Button component={Link} to="/masters/products/new" leftSection={<IconPlus size={16} aria-hidden />}>{t('products.new')}</Button> : undefined}
      />
      <DataTable<ProductListItem>
        queryKey="products"
        caption={t('products.title')}
        columns={columns}
        fetcher={(p) => productsApi.list(p)}
        searchPlaceholder={t('products.searchPlaceholder')}
        filters={[
          { key: 'type', label: t('products.type'), type: 'select', options: PRODUCT_TYPES.map((v) => ({ value: v, label: t(`products.types.${v}`) })) },
          { key: 'category_id', label: t('products.category'), type: 'select', options: categories },
          { key: 'is_active', label: t('common.active'), type: 'select', default: 'true', options: [{ value: 'true', label: tc('common.yes') }, { value: 'false', label: tc('common.no') }] },
        ]}
        rowHref={(r) => `/masters/products/${r.id}`}
        exportPath="/products"
        exportPermission="masterdata.product.export"
        emptyState={{
          title: t('products.empty'),
          description: t('products.emptyHint'),
          action: can('masterdata.product.create') ? <Button component={Link} to="/masters/products/new">{t('products.createFirst')}</Button> : undefined,
        }}
      />
    </>
  );
}
