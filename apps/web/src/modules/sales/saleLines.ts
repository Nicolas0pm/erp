import { useMemo } from 'react';
import { productsApi } from '@/api/endpoints';
import { isApiError } from '@/api/http';
import type { ProductOut } from '@/api/types';
import type { DocLineIn, DocLineOut, SalesOrderLineOut } from '@/api/manual/sales';
import type { TaxRef } from '@/shared/documents/calc';
import { newLineKey, type EditorLine, type LineProductService, type UomOpt } from '@/shared/documents/lineTypes';
import { useTaxes, useUoms } from '@/modules/masterdata/lookups';

/** Impuestos de venta y unidades para el editor de líneas de ventas. */
export function useSaleLookups(): { taxRefs: TaxRef[]; allTaxRefs: Map<string, TaxRef>; uomOpts: UomOpt[] } {
  const taxes = useTaxes('sale');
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

/** Origen de productos de ventas: precio de venta, unidad base e impuestos de venta del producto. */
export function useSaleProductService(taxRefs: Map<string, TaxRef>, uomOpts: UomOpt[]): LineProductService {
  return useMemo<LineProductService>(() => {
    const cache = new Map<string, ProductOut>();
    return {
      search: async (q) => (await productsApi.list({ page: 1, page_size: 20, q, filters: { is_active: 'true' } })).items.map((p) => ({ id: p.id, sku: p.sku, name: p.name })),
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
        return {
          product_label: `${p.sku} · ${p.name}`,
          description: p.name,
          uom_id: p.uom_id,
          uom_category_id: uomOpts.find((u) => u.id === p.uom_id)?.category_id ?? null,
          unit_price: p.sale_price,
          taxes: p.sale_tax_ids.map((id) => taxRefs.get(id)).filter((t): t is TaxRef => !!t),
        };
      },
    };
  }, [taxRefs, uomOpts]);
}

export function saleLineToEditor(l: DocLineOut | SalesOrderLineOut, uomOpts: UomOpt[], extra?: Record<string, string>): EditorLine {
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
    tracking: extra ?? ('qty_reserved' in l ? { reserved: l.deliverable ? l.qty_reserved : '', delivered: l.qty_delivered, invoiced: l.qty_invoiced } : undefined),
  };
}

export function saleEditorToLineIn(lines: EditorLine[], links?: Record<string, { order_line_id?: string | null; delivery_line_id?: string | null }>): (DocLineIn & { order_line_id?: string | null; delivery_line_id?: string | null })[] {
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
    ...(l.id && links?.[l.id] ? links[l.id] : {}),
  }));
}
