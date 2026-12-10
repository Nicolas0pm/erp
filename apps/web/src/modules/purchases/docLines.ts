import { useMemo } from 'react';
import { productsApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import type { ProductOut } from '@/api/types';
import type { DocLineIn, PurchaseOrderLineOut, SupplierInvoiceLineOut } from '@/api/docs';
import type { TaxRef } from '@/shared/documents/calc';
import { emptyLine, newLineKey, type EditorLine, type LineProductService, type UomOpt } from '@/shared/documents/lineTypes';
import { useTaxes, useUoms } from '@/modules/masterdata/lookups';

/** Impuestos de compra y unidades para el editor de líneas de compras. */
export function usePurchaseLookups(): { taxRefs: TaxRef[]; allTaxRefs: Map<string, TaxRef>; uomOpts: UomOpt[] } {
  const taxes = useTaxes('purchase');
  const uoms = useUoms();
  return useMemo(() => {
    const toRef = (t: { id: string; name: string; rate: string }): TaxRef => ({ id: t.id, name: t.name, rate: t.rate });
    return {
      taxRefs: taxes.map(toRef),
      allTaxRefs: new Map(taxes.map((t) => [t.id, toRef(t)])),
      uomOpts: uoms.filter((u) => u.is_active).map((u) => ({ id: u.id, code: u.code, category_id: u.category_id })),
    };
  }, [taxes, uoms]);
}

/** Origen de productos de compras: precio = coste estándar, unidad de compra e impuestos de compra del producto. */
export function usePurchaseProductService(taxRefs: Map<string, TaxRef>, uomOpts: UomOpt[]): LineProductService {
  return useMemo<LineProductService>(() => {
    const cache = new Map<string, ProductOut>();
    return {
      search: async (q) => {
        const page = await productsApi.list({ page: 1, page_size: 20, q, filters: { is_active: 'true' } });
        return page.items.map((p) => ({ id: p.id, sku: p.sku, name: p.name }));
      },
      lookup: async (code) => {
        try {
          const p = await productsApi.lookup(code);
          cache.set(p.id, p);
          return { id: p.id, sku: p.sku, name: p.name };
        } catch (e) {
          if (isApiError(e) && e.status === 404) return null;
          throw e;
        }
      },
      defaults: async (hit) => {
        const p = cache.get(hit.id) ?? (await productsApi.get(hit.id));
        const uom = p.purchase_uom_id ?? p.uom_id;
        return {
          product_label: `${p.sku} · ${p.name}`,
          description: p.name,
          uom_id: uom,
          uom_category_id: uomOpts.find((u) => u.id === uom)?.category_id ?? null,
          unit_price: p.standard_cost ?? '0',
          taxes: p.purchase_tax_ids.map((id) => taxRefs.get(id)).filter((t): t is TaxRef => !!t),
        };
      },
    };
  }, [taxRefs, uomOpts]);
}

export function lineOutToEditor(l: PurchaseOrderLineOut | SupplierInvoiceLineOut, uomOpts: UomOpt[]): EditorLine {
  return {
    key: newLineKey(),
    id: l.id,
    product_id: l.product_id,
    product_label: l.product_id ? l.description : '',
    description: l.description,
    quantity: l.quantity,
    uom_id: l.uom_id,
    uom_category_id: uomOpts.find((u) => u.id === l.uom_id)?.category_id ?? null,
    unit_price: l.unit_price,
    discount_percent: l.discount_percent,
    taxes: l.taxes.map((t) => ({ id: t.tax_id, name: t.name, rate: t.rate })),
    tracking: 'qty_received' in l ? { received: l.qty_received, invoiced: l.qty_invoiced } : undefined,
  };
}

export function editorToLineIn(lines: EditorLine[]): DocLineIn[] {
  return lines.map((l, i) => ({
    ...(l.id ? { id: l.id } : {}),
    product_id: l.product_id,
    description: l.description.trim() || l.product_label,
    quantity: l.quantity || '0',
    uom_id: l.uom_id,
    unit_price: l.unit_price || '0',
    discount_percent: l.discount_percent || '0',
    tax_ids: l.taxes.map((t) => t.id),
    sequence: i + 1,
  }));
}

export { emptyLine };
