import type { TaxRef } from './calc';

/** Línea tal como se edita en el cliente (genérica: compras y, en la Fase C, ventas). */
export interface EditorLine {
  /** Clave local estable (no es el id del servidor). */
  key: string;
  /** Id de la línea en el servidor (ausente = nueva). */
  id?: string;
  product_id: string | null;
  /** "SKU · nombre" mostrado en la celda de producto. */
  product_label: string;
  description: string;
  quantity: string;
  uom_id: string;
  /** Categoría de unidades del producto: restringe las unidades elegibles. */
  uom_category_id?: string | null;
  unit_price: string;
  discount_percent: string;
  taxes: TaxRef[];
  /** Columnas de solo lectura de seguimiento (recibido, facturado...), por clave. */
  tracking?: Record<string, string>;
}

export interface ProductHit {
  id: string;
  sku: string;
  name: string;
}

export interface ProductLineDefaults {
  product_label: string;
  description: string;
  uom_id: string;
  uom_category_id: string | null;
  unit_price: string;
  taxes: TaxRef[];
}

/** Origen de productos del editor: búsqueda, alta por código exacto y valores por defecto (precio de venta o de compra). */
export interface LineProductService {
  search: (q: string, signal?: AbortSignal) => Promise<ProductHit[]>;
  /** Código exacto (SKU o código de barras). `null` si no existe. */
  lookup: (code: string) => Promise<ProductHit | null>;
  defaults: (hit: ProductHit) => Promise<ProductLineDefaults>;
}

export interface UomOpt {
  id: string;
  code: string;
  category_id: string;
}

let seq = 0;
export const newLineKey = () => `ln-${Date.now().toString(36)}-${(seq += 1)}`;

export function emptyLine(partial: Partial<EditorLine> = {}): EditorLine {
  return {
    key: newLineKey(), product_id: null, product_label: '', description: '', quantity: '1', uom_id: '', unit_price: '0',
    discount_percent: '0', taxes: [], ...partial,
  };
}
