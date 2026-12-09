import { useQuery } from '@tanstack/react-query';
import {
  categoriesApi, paymentMethodsApi, paymentTermsApi, taxesApi, uomsApi, warehousesApi, currenciesApi,
} from '@/api/endpoints';
import type { TaxOut, UomOut } from '@/api/types';
import { usePermissions } from '@/shared/hooks/usePermissions';

export interface Option {
  value: string;
  label: string;
}

const STALE = 5 * 60_000;

function useLookup<T>(key: string, perm: string, fn: () => Promise<T>) {
  const { can } = usePermissions();
  return useQuery({ queryKey: ['lookups', key], queryFn: fn, enabled: can(perm), staleTime: STALE });
}

/** Listas para selectores. Si falta el permiso de lectura, devuelven vacío (el campo queda sin opciones). */
export function useTaxOptions(scope?: 'sale' | 'purchase'): Option[] {
  const q = useLookup('taxes', 'masterdata.tax.view', () => taxesApi.list());
  return (q.data ?? []).filter((t) => t.is_active && (!scope || t.scope === scope)).map((t) => ({ value: t.id, label: `${t.name} (${t.rate} %)` }));
}
export function useUoms(): UomOut[] {
  const q = useLookup('uoms', 'masterdata.uom.view', () => uomsApi.categories());
  return (q.data ?? []).flatMap((c) => c.uoms);
}
export function useUomOptions(): Option[] {
  return useUoms().filter((u) => u.is_active).map((u) => ({ value: u.id, label: `${u.name} (${u.code})` }));
}
export function useCategoryOptions(): Option[] {
  const q = useLookup('categories', 'masterdata.product.view', () => categoriesApi.list());
  return (q.data ?? []).map((c) => ({ value: c.id, label: c.path }));
}
export function usePaymentTermOptions(): Option[] {
  const q = useLookup('payment-terms', 'masterdata.payment_term.view', () => paymentTermsApi.list());
  return (q.data ?? []).map((p) => ({ value: p.id, label: p.name }));
}
export function usePaymentMethodOptions(): Option[] {
  const q = useLookup('payment-methods', 'masterdata.payment_method.view', () => paymentMethodsApi.list());
  return (q.data ?? []).map((p) => ({ value: p.id, label: p.name }));
}
export function useWarehouseOptions(): Option[] {
  const q = useLookup('warehouses', 'inventory.warehouse.view', () => warehousesApi.list(true));
  return (q.data ?? []).map((w) => ({ value: w.id, label: `${w.code} · ${w.name}` }));
}
export function useCurrencyOptions(): Option[] {
  const q = useLookup('currencies', 'masterdata.currency.view', () => currenciesApi.list(true));
  return (q.data ?? []).map((c) => ({ value: c.code, label: `${c.code} · ${c.name}` }));
}

/** Impuestos activos con su tasa (para el editor de líneas y el cálculo de totales). */
export function useTaxes(scope?: 'sale' | 'purchase'): TaxOut[] {
  const q = useLookup('taxes', 'masterdata.tax.view', () => taxesApi.list());
  return (q.data ?? []).filter((t) => t.is_active && (!scope || t.scope === scope));
}
export function useAllTaxes(): TaxOut[] {
  const q = useLookup('taxes', 'masterdata.tax.view', () => taxesApi.list());
  return q.data ?? [];
}
