/**
 * TIPOS MANUALES de inventario, compras y tesorería (Fase B), escritos a partir de docs/03-api.md §3, §5 y §6.
 * Aislados aquí a propósito: apps/api/openapi.json aún no incluye estas rutas. Cuando el backend las publique,
 * se regenera Orval (`npm run api:generate`) y este directorio se sustituye por el cliente generado.
 */
import type { RelatedDocRef, UserRef } from '../types';

type Decimal = string;
type UUID = string;
type ISODate = string;

export interface IdName { id: UUID; code?: string; name: string }
export interface ProductRef { id: UUID; sku: string; name: string; uom_code?: string }
export interface WarehouseRef { id: UUID; code: string; name: string }

// ----- Documentos comerciales (03 §0.1, §0.2) -----
export interface DocLineIn {
  id?: UUID;
  product_id: UUID | null;
  description: string;
  quantity: Decimal;
  uom_id: UUID;
  unit_price: Decimal;
  discount_percent: Decimal;
  tax_ids: UUID[];
  sequence: number;
}
export interface DocLineOut extends DocLineIn {
  id: UUID;
  line_subtotal: Decimal;
  line_total: Decimal;
  taxes: { tax_id: UUID; name: string; rate: Decimal }[];
}
export interface Totals {
  currency_code: string;
  subtotal: Decimal;
  tax_total: Decimal;
  total: Decimal;
  tax_breakdown: { tax_id: UUID; name: string; rate: Decimal; base: Decimal; amount: Decimal }[];
}
export interface PartnerSnapshot { partner_id: UUID; code: string; name: string; tax_id: string | null }

export interface DocListItem {
  id: UUID;
  number: string | null;
  status: string;
  date: ISODate;
  partner?: IdName;
  total?: Decimal;
  currency_code?: string;
  expected_date?: ISODate | null;
  receipt_status?: string;
  invoice_status?: string;
  supplier_invoice_number?: string;
  payment_status?: string;
  due_date?: ISODate | null;
  amount_residual?: Decimal;
  order?: RelatedDocRef | null;
  warehouse?: WarehouseRef;
  version?: number;
}
export interface Page<T> { items: T[]; total: number; page: number; page_size: number }

export interface CommercialDocIn {
  partner_id: UUID;
  date: ISODate;
  prices_include_tax: boolean;
  payment_term_id?: UUID | null;
  payment_method_id?: UUID | null;
  notes?: string | null;
  internal_notes?: string | null;
  lines: DocLineIn[];
}
interface CommercialDocOut extends CommercialDocIn, Partial<{ created_at: string; created_by: UserRef; updated_at: string; updated_by: UserRef }> {
  id: UUID;
  number: string | null;
  status: string;
  version: number;
  partner: PartnerSnapshot;
  lines: DocLineOut[];
  totals: Totals;
  related: RelatedDocRef[];
  currency_code?: string;
}

// ----- Órdenes de compra (03 §5.1) -----
export interface PurchaseOrderIn extends CommercialDocIn { warehouse_id: UUID; expected_date?: ISODate | null }
export interface PurchaseOrderLineOut extends DocLineOut { qty_received: Decimal; qty_invoiced: Decimal }
export interface PurchaseOrderOut extends Omit<CommercialDocOut, 'lines'> {
  warehouse: WarehouseRef;
  expected_date: ISODate | null;
  receipt_status: 'pending' | 'partial' | 'received';
  invoice_status: string;
  lines: PurchaseOrderLineOut[];
}
export type PurchaseOrderStatus = 'draft' | 'confirmed' | 'received_partial' | 'received' | 'closed' | 'cancelled';

export interface PendingLine {
  order_line_id: UUID;
  product_id: UUID | null;
  sku: string | null;
  description: string;
  uom_id: UUID;
  ordered: Decimal;
  received: Decimal;
  invoiced: Decimal;
  pending: Decimal;
}

// ----- Recepciones (03 §5.2) -----
export interface ReceiptLineOut {
  id: UUID;
  order_line_id: UUID;
  product: ProductRef;
  description: string;
  quantity: Decimal;
  uom: { id: UUID; code: string };
  unit_cost: Decimal;
}
/** Elemento de listado de recepciones (plano, a diferencia del resto de documentos). */
export interface ReceiptListItem {
  id: UUID;
  number: string;
  status: string;
  date: ISODate;
  order_id: UUID;
  order_number: string;
  partner: IdName;
  warehouse: WarehouseRef;
  supplier_delivery_note: string | null;
  version: number;
}
export interface ReceiptOut {
  id: UUID;
  number: string | null;
  status: 'draft' | 'validated' | 'cancelled';
  date: ISODate;
  order: RelatedDocRef;
  partner: PartnerSnapshot;
  warehouse: WarehouseRef;
  supplier_delivery_note: string | null;
  lines: ReceiptLineOut[];
  related: RelatedDocRef[];
  version: number;
}
export interface ReceiptCreate {
  order_id: UUID;
  warehouse_id?: UUID;
  date: ISODate;
  supplier_delivery_note?: string | null;
  lines?: { order_line_id: UUID; quantity: Decimal }[];
}

// ----- Facturas de proveedor (03 §5.3) -----
export interface SupplierInvoiceIn extends CommercialDocIn {
  supplier_invoice_number: string;
  due_dates_override?: { due_date: ISODate; amount: Decimal }[] | null;
}
export interface SupplierInvoiceOut extends CommercialDocOut {
  supplier_invoice_number: string;
  internal_number?: string | null;
  installments?: { due_date: ISODate; amount: Decimal; amount_paid: Decimal }[];
  amount_paid?: Decimal;
  amount_residual?: Decimal;
  payment_status?: 'pending' | 'partial' | 'paid' | 'overdue';
}
export interface SupplierInvoiceGenerate {
  source_type: 'order' | 'receipt';
  source_ids: UUID[];
  lines?: { source_line_id: UUID; quantity: Decimal }[];
  supplier_invoice_number: string;
  date: ISODate;
}

// ----- Inventario (03 §3) -----
export interface StockRow {
  product: ProductRef;
  warehouse: WarehouseRef;
  on_hand: Decimal;
  reserved: Decimal;
  available: Decimal;
  incoming: Decimal;
  avg_cost?: Decimal;
  value?: Decimal;
}
export interface StockMoveOut {
  id: UUID;
  date: ISODate;
  move_type: string;
  product: ProductRef;
  warehouse: WarehouseRef;
  /** Siempre positiva; el signo lo da `direction`. */
  quantity: Decimal;
  direction: number;
  unit_cost?: Decimal;
  total_value?: Decimal;
  source: RelatedDocRef;
  user?: UserRef;
  created_at?: string;
}
export interface KardexRow {
  move: StockMoveOut;
  qty_in: Decimal;
  qty_out: Decimal;
  balance_qty: Decimal;
  avg_cost_after?: Decimal;
  balance_value?: Decimal;
}
export interface KardexOut {
  product: ProductRef;
  warehouse: WarehouseRef | null;
  opening: { quantity: Decimal; value?: Decimal };
  rows: KardexRow[];
  total: number;
  page: number;
  page_size: number;
}
export interface AdjustmentLineIn { id?: UUID; product_id: UUID; quantity_delta: Decimal; unit_cost?: Decimal | null; note?: string | null }
export interface AdjustmentIn { warehouse_id: UUID; date: ISODate; reason: string; lines: AdjustmentLineIn[] }
export interface AdjustmentLineOut extends AdjustmentLineIn { id: UUID; line_no: number; product: ProductRef }
export interface AdjustmentOut {
  id: UUID;
  number: string | null;
  status: 'draft' | 'confirmed' | 'cancelled';
  warehouse: WarehouseRef;
  date: ISODate;
  reason: string;
  lines: AdjustmentLineOut[];
  related?: RelatedDocRef[];
  version: number;
}
export interface AdjustmentListItem {
  id: UUID;
  number: string | null;
  date: ISODate;
  warehouse: WarehouseRef;
  reason: string;
  status: 'draft' | 'confirmed' | 'cancelled';
  lines_count: number;
  version: number;
}

// ----- Tesorería mínima (03 §6) -----
export interface PaymentIn {
  direction: 'inbound' | 'outbound';
  partner_id: UUID;
  date: ISODate;
  amount: Decimal;
  payment_method_id: UUID;
  reference?: string | null;
  notes?: string | null;
  allocations: { document_type: 'sales_invoice' | 'supplier_invoice'; document_id: UUID; amount: Decimal }[];
}
export interface PaymentOut {
  id: UUID;
  number: string | null;
  direction: 'inbound' | 'outbound';
  status: 'posted' | 'cancelled';
  date: ISODate;
  partner: IdName;
  amount: Decimal;
  currency_code: string;
  payment_method: { id: UUID; name: string };
  reference: string | null;
  allocations: { document: RelatedDocRef; amount: Decimal }[];
  version: number;
}
export interface PaymentListItem {
  id: UUID;
  number: string | null;
  date: ISODate;
  direction: 'inbound' | 'outbound';
  partner: IdName;
  amount: Decimal;
  currency_code: string;
  status: 'posted' | 'cancelled';
  payment_method: { id: UUID; name: string };
  reference: string | null;
  version: number;
}
export interface OpenItem { document: RelatedDocRef; due_date: ISODate; total: Decimal; residual: Decimal }
export interface RelatedOut { origin: RelatedDocRef[]; targets: RelatedDocRef[] }
