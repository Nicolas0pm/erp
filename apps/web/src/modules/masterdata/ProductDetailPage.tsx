import { useRef, useState } from 'react';
import { ActionIcon, Alert, Button, FileButton, Group, Image, Menu, Paper, SimpleGrid, Stack, Tabs, Text } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconDots, IconLock } from '@tabler/icons-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useFormContext, useWatch } from 'react-hook-form';
import { useNavigate, useParams, useSearchParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';
import { productsApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import type { ProductIn, ProductOut } from '@/api/types';
import { useConfirm } from '@/shared/components/ConfirmDialog';
import { MasterForm, hasErrorsIn } from '@/shared/components/MasterForm';
import { PageHeader } from '@/shared/components/PageHeader';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { ErrorState, FormSkeleton } from '@/shared/components/states';
import { MoneyField, MultiSelectField, SelectField, TextField, TextareaField } from '@/shared/components/fields';
import { Money, Qty } from '@/shared/components/ValueText';
import { useActionMutation } from '@/shared/hooks/useActionMutation';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { errorMessage } from '@/shared/lib/errors';
import { blankToNull, decimalString, optionalText, requiredText } from '@/shared/lib/forms';
import { useCategoryOptions, useTaxOptions, useUomOptions } from './lookups';
import { PRODUCT_TYPES } from './ProductsPage';

const schema = z.object({
  sku: requiredText(60), name: requiredText(200), description: optionalText(2000),
  type: z.enum(['storable', 'consumable', 'service']), category_id: z.string(), uom_id: z.string().min(1, 'validation.required'), purchase_uom_id: z.string(),
  barcode: optionalText(60), sale_price: decimalString({ required: true, min: '0' }), standard_cost: decimalString({ required: true, min: '0' }),
  sale_tax_ids: z.array(z.string()), purchase_tax_ids: z.array(z.string()), notes: optionalText(2000),
});
type V = z.infer<typeof schema>;

const MAX_IMAGE = 1024 * 1024;
const IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/webp'];

function toValues(p?: ProductOut): V {
  return {
    sku: p?.sku ?? '', name: p?.name ?? '', description: p?.description ?? '', type: p?.type ?? 'storable', category_id: p?.category_id ?? '',
    uom_id: p?.uom_id ?? '', purchase_uom_id: p?.purchase_uom_id ?? '', barcode: p?.barcode ?? '', sale_price: p?.sale_price ?? '', standard_cost: p?.standard_cost ?? '0',
    sale_tax_ids: p?.sale_tax_ids ?? [], purchase_tax_ids: p?.purchase_tax_ids ?? [], notes: p?.notes ?? '',
  };
}
function toPayload(v: V, canCost: boolean, prev?: ProductOut): ProductIn {
  const service = v.type === 'service';
  return {
    sku: v.sku.trim(), name: v.name.trim(), description: blankToNull(v.description), type: v.type, category_id: v.category_id || null, uom_id: v.uom_id,
    purchase_uom_id: v.purchase_uom_id || null, barcode: service ? null : blankToNull(v.barcode), sale_price: v.sale_price,
    standard_cost: canCost ? v.standard_cost : (prev?.standard_cost ?? '0'), sale_tax_ids: v.sale_tax_ids, purchase_tax_ids: v.purchase_tax_ids, notes: blankToNull(v.notes),
  };
}

function ImagePanel({ product, canEdit }: { product: ProductOut; canEdit: boolean }) {
  const { t } = useTranslation('masters');
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const reset = useRef<() => void>(null);
  const up = useActionMutation({ mutationFn: (f: File) => productsApi.uploadImage(product.id, f), invalidate: ['products'], successMessage: t('products.imageSaved') });
  const onFile = async (file: File | null) => {
    if (!file) return;
    setError(null);
    if (!IMAGE_TYPES.includes(file.type)) return setError(t('products.imageType'));
    if (file.size > MAX_IMAGE) return setError(t('products.imageSize'));
    try { await up.mutateAsync(file); await qc.invalidateQueries({ queryKey: ['products'] }); } catch (e) {
      setError(isApiError(e) && e.status === 413 ? t('products.imageSize') : isApiError(e) && e.code === 'UNSUPPORTED_FILE_TYPE' ? t('products.imageType') : null);
    } finally { reset.current?.(); }
  };
  return (
    <Group align="flex-start" gap="lg">
      {product.image_url ? <Image src={product.image_url} alt={t('products.imageAlt', { name: product.name })} w={160} h={160} fit="contain" radius="md" loading="lazy" /> : <Text c="dimmed">{t('products.noImage')}</Text>}
      <Stack gap="xs">
        {canEdit && <FileButton resetRef={reset} onChange={(f) => void onFile(f)} accept={IMAGE_TYPES.join(',')}>{(props) => <Button {...props} variant="default" loading={up.isPending}>{t('products.imageChange')}</Button>}</FileButton>}
        <Text size="xs" c="dimmed">{t('products.imageHint')}</Text>
        {error && <Text size="sm" c="var(--erp-danger-fg)" role="alert">{error}</Text>}
      </Stack>
    </Group>
  );
}

function Tabbed({ product, canCost, canEdit }: { product?: ProductOut; canCost: boolean; canEdit: boolean }) {
  const { t } = useTranslation('masters');
  const { can } = usePermissions();
  const [sp, setSp] = useSearchParams();
  const { control, formState: { errors } } = useFormContext<V>();
  const type = useWatch({ control, name: 'type' });
  const uoms = useUomOptions();
  const categories = useCategoryOptions();
  const saleTaxes = useTaxOptions('sale');
  const purchaseTaxes = useTaxOptions('purchase');
  const service = type === 'service';
  const locked = Boolean(product) && Boolean(product?.stock_summary && Number(product.stock_summary.on_hand) !== 0);
  const showStock = Boolean(product) && !service && can('inventory.stock.view');
  let tab = sp.get('tab') ?? 'general';
  if (tab === 'stock' && !showStock) tab = 'general';
  const dot = (fields: string[]) => hasErrorsIn(errors, fields) ? <span role="img" aria-label={t('products.tabHasErrors')} style={{ width: 8, height: 8, borderRadius: 4, background: 'var(--erp-danger)', display: 'inline-block', marginLeft: 6 }} /> : null;

  return (
    <Tabs value={tab} onChange={(v) => setSp({ tab: v ?? 'general' }, { replace: true })} keepMounted>
      <Tabs.List aria-label={t('products.sections')}>
        <Tabs.Tab value="general">{t('products.tabs.general')}{dot(['sku', 'name', 'type', 'category_id', 'uom_id', 'barcode'])}</Tabs.Tab>
        <Tabs.Tab value="prices">{t('products.tabs.prices')}{dot(['sale_price', 'standard_cost', 'sale_tax_ids', 'purchase_tax_ids'])}</Tabs.Tab>
        {showStock && <Tabs.Tab value="stock">{t('products.tabs.stock')}</Tabs.Tab>}
        {product && <Tabs.Tab value="image">{t('products.tabs.image')}</Tabs.Tab>}
      </Tabs.List>
      <Tabs.Panel value="general" pt="md">
        <Stack gap="md">
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <TextField<V> name="sku" label={t('products.sku')} required />
            <TextField<V> name="name" label={t('products.name')} required />
          </SimpleGrid>
          <TextareaField<V> name="description" label={t('products.description')} />
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <SelectField<V> name="type" label={t('products.type')} required data={PRODUCT_TYPES.map((v) => ({ value: v, label: t(`products.types.${v}`) }))} disabled={locked} description={locked ? t('products.locked') : undefined} />
            <SelectField<V> name="category_id" label={t('products.category')} clearable searchable data={categories} />
            <SelectField<V> name="uom_id" label={t('products.baseUom')} required searchable data={uoms} disabled={locked} description={locked ? <><IconLock size={12} aria-hidden /> {t('products.locked')}</> : undefined} />
            <SelectField<V> name="purchase_uom_id" label={t('products.purchaseUom')} clearable searchable data={uoms} />
            {!service && <TextField<V> name="barcode" label={t('products.barcode')} />}
          </SimpleGrid>
          <TextareaField<V> name="notes" label={t('products.notes')} />
        </Stack>
      </Tabs.Panel>
      <Tabs.Panel value="prices" pt="md">
        <Stack gap="md">
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <MoneyField<V> name="sale_price" label={t('products.salePrice')} required decimals={6} />
            {canCost && <MoneyField<V> name="standard_cost" label={t('products.standardCost')} required decimals={6} description={t('products.costHint')} />}
          </SimpleGrid>
          <SimpleGrid cols={{ base: 1, md: 2 }}>
            <MultiSelectField<V> name="sale_tax_ids" label={t('products.saleTaxes')} data={saleTaxes} />
            <MultiSelectField<V> name="purchase_tax_ids" label={t('products.purchaseTaxes')} data={purchaseTaxes} />
          </SimpleGrid>
        </Stack>
      </Tabs.Panel>
      {showStock && product && (
        <Tabs.Panel value="stock" pt="md">
          {product.stock_summary ? (
            <SimpleGrid cols={{ base: 2, md: 5 }}>
              {(['on_hand', 'reserved', 'available', 'incoming'] as const).map((k) => (
                <Paper key={k} p="md"><Text size="sm" c="dimmed">{t(`products.stock.${k}`)}</Text><Text fz="var(--erp-fs-xl)" fw={600}><Qty value={product.stock_summary?.[k] ?? '0'} /></Text></Paper>
              ))}
              {canCost && product.avg_cost !== undefined && <Paper p="md"><Text size="sm" c="dimmed">{t('products.stock.avgCost')}</Text><Text fz="var(--erp-fs-xl)" fw={600}><Money value={product.avg_cost} decimals={4} /></Text></Paper>}
            </SimpleGrid>
          ) : <Text c="dimmed">{t('products.stock.none')}</Text>}
        </Tabs.Panel>
      )}
      {product && <Tabs.Panel value="image" pt="md"><ImagePanel product={product} canEdit={canEdit} /></Tabs.Panel>}
    </Tabs>
  );
}

export function ProductDetailPage() {
  const { id } = useParams();
  const isNew = id === undefined;
  const { t } = useTranslation('masters');
  const { t: tc } = useTranslation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const confirm = useConfirm();
  const { can } = usePermissions();
  const q = useQuery({ queryKey: ['products', 'detail', id], queryFn: () => productsApi.get(id as string), enabled: !isNew });
  const toggle = useActionMutation({
    mutationFn: (p: ProductOut) => (p.is_active ? productsApi.deactivate(p.id, p.version) : productsApi.activate(p.id, p.version)),
    invalidate: ['products'], successMessage: tc('actions.saved'),
  });

  if (!isNew && q.isLoading) return <FormSkeleton fields={8} />;
  if (!isNew && (q.isError || !q.data)) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const p = q.data;
  const canCost = can('masterdata.product.view_cost');
  const readOnly = isNew ? !can('masterdata.product.create') : !can('masterdata.product.edit');
  const title = isNew ? t('products.new') : (p?.name ?? '');

  const onDelete = async () => {
    if (!p) return;
    if (!(await confirm({ title: t('common.deleteTitle', { name: p.name }), message: t('products.deleteMessage'), confirmLabel: tc('actions.delete'), danger: true }))) return;
    try {
      await productsApi.remove(p.id);
      await qc.invalidateQueries({ queryKey: ['products'] });
      void navigate('/masters/products', { replace: true });
    } catch (e) {
      if (isApiError(e) && e.code === 'HAS_DEPENDENCIES') {
        if (await confirm({ title: t('products.hasDeps'), message: t('products.hasDepsMessage'), confirmLabel: t('common.deactivate') })) toggle.mutate(p);
      } else notifications.show({ color: 'red', message: errorMessage(tc, e) });
    }
  };

  return (
    <>
      <PageHeader
        title={title}
        description={p ? `${p.sku} · ${t(`products.types.${p.type}`)}` : undefined}
        breadcrumbs={[{ label: t('products.title'), to: '/masters/products' }, { label: title }]}
        badges={p ? <StatusBadge code={p.is_active ? 'active' : 'inactive'} /> : undefined}
        actions={p && can('masterdata.product.edit') ? (
          <Menu position="bottom-end">
            <Menu.Target><ActionIcon size="lg" aria-label={tc('table.rowMenu')}><IconDots size={20} /></ActionIcon></Menu.Target>
            <Menu.Dropdown>
              <Menu.Item onClick={async () => { if (!p.is_active || (await confirm({ title: t('common.deactivateTitle', { name: p.name }), message: t('products.deactivateMessage'), confirmLabel: t('common.deactivate'), danger: true }))) toggle.mutate(p); }}>{p.is_active ? t('common.deactivate') : t('common.activate')}</Menu.Item>
              <Menu.Item color="red" onClick={() => void onDelete()}>{tc('actions.delete')}</Menu.Item>
            </Menu.Dropdown>
          </Menu>
        ) : undefined}
      />
      {p && !p.is_active && <Alert color="gray" mb="md" role="status">{t('products.inactiveText')}</Alert>}
      <MasterForm<V>
        key={`${id ?? 'new'}-${p?.version ?? 0}`}
        schema={schema}
        defaultValues={toValues(p)}
        readOnly={readOnly}
        fieldLabels={{ sku: t('products.sku'), name: t('products.name'), uom_id: t('products.baseUom'), sale_price: t('products.salePrice'), standard_cost: t('products.standardCost') }}
        onReload={() => void q.refetch()}
        onSubmit={async (v) => {
          const payload = toPayload(v, canCost, p);
          const saved = isNew ? await productsApi.create(payload) : await productsApi.update(id, { ...payload, version: p?.version ?? 0 });
          await qc.invalidateQueries({ queryKey: ['products'] });
          notifications.show({ color: 'green', message: tc('actions.saved') });
          if (isNew) void navigate(`/masters/products/${saved.id}`, { replace: true });
        }}
      >
        <Tabbed product={p} canCost={canCost} canEdit={can('masterdata.product.edit')} />
      </MasterForm>
    </>
  );
}
