/**
 * Cliente manual (apiFetch) de inventario, compras y tesorería (Fase B). Contrato: docs/03-api.md §3, §5, §6.
 * Se sustituirá por el cliente generado cuando openapi.json publique estas rutas (ver types.ts).
 */
import { apiFetch, type QueryValue } from '../http';
import { listQuery } from '../endpoints';
import type { ListParams, UUID } from '../types';
import type {
  AdjustmentIn, AdjustmentListItem, AdjustmentOut, DocListItem, KardexOut, OpenItem, Page, PaymentIn, PaymentListItem,
  PaymentOut, PendingLine, PurchaseOrderIn, PurchaseOrderOut, ReceiptCreate, ReceiptListItem, ReceiptOut, RelatedOut, StockMoveOut,
  StockRow, SupplierInvoiceGenerate, SupplierInvoiceIn, SupplierInvoiceOut,
} from './types';

const post = <T>(path: string, body?: unknown) => apiFetch<T>(path, { method: 'POST', body });
const lq = (p: ListParams) => listQuery(p);

export const stockApi = {
  list: (p: ListParams) => apiFetch<Page<StockRow>>('/inventory/stock', { query: lq(p) }),
  moves: (p: ListParams) => apiFetch<Page<StockMoveOut>>('/inventory/moves', { query: lq(p) }),
  kardex: (productId: UUID, q: Record<string, QueryValue>) =>
    apiFetch<KardexOut>(`/inventory/products/${productId}/kardex`, { query: q }),
  /** Existencias de un producto en un almacén (referencia informativa del ajuste). */
  onHand: (productId: UUID, warehouseId: UUID) =>
    apiFetch<Page<StockRow>>('/inventory/stock', { query: { product_id: productId, warehouse_id: warehouseId, page_size: 1 } }),
};

export const adjustmentsApi = {
  list: (p: ListParams) => apiFetch<Page<AdjustmentListItem>>('/inventory/adjustments', { query: lq(p) }),
  get: (id: UUID) => apiFetch<AdjustmentOut>(`/inventory/adjustments/${id}`),
  create: (body: AdjustmentIn) => post<AdjustmentOut>('/inventory/adjustments', body),
  update: (id: UUID, body: Partial<AdjustmentIn> & { version: number }) =>
    apiFetch<AdjustmentOut>(`/inventory/adjustments/${id}`, { method: 'PATCH', body }),
  confirm: (id: UUID, version: number) => post<AdjustmentOut>(`/inventory/adjustments/${id}/confirm`, { version }),
  cancel: (id: UUID, version: number) => post<AdjustmentOut>(`/inventory/adjustments/${id}/cancel`, { version }),
};

export const ordersApi = {
  list: (p: ListParams) => apiFetch<Page<DocListItem>>('/purchases/orders', { query: lq(p) }),
  get: (id: UUID) => apiFetch<PurchaseOrderOut>(`/purchases/orders/${id}`),
  create: (body: PurchaseOrderIn) => post<PurchaseOrderOut>('/purchases/orders', body),
  update: (id: UUID, body: Partial<PurchaseOrderIn> & { version: number }) =>
    apiFetch<PurchaseOrderOut>(`/purchases/orders/${id}`, { method: 'PATCH', body }),
  confirm: (id: UUID, version: number) => post<PurchaseOrderOut>(`/purchases/orders/${id}/confirm`, { version }),
  cancel: (id: UUID, version: number, reason: string) => post<PurchaseOrderOut>(`/purchases/orders/${id}/cancel`, { version, reason }),
  close: (id: UUID, version: number, reason: string) => post<PurchaseOrderOut>(`/purchases/orders/${id}/close`, { version, reason }),
  pendingLines: (id: UUID, forDoc: 'receipt' | 'invoice') =>
    apiFetch<PendingLine[]>(`/purchases/orders/${id}/pending-lines`, { query: { for: forDoc } }),
};

export const receiptsApi = {
  list: (p: ListParams) => apiFetch<Page<ReceiptListItem>>('/purchases/receipts', { query: lq(p) }),
  get: (id: UUID) => apiFetch<ReceiptOut>(`/purchases/receipts/${id}`),
  create: (body: ReceiptCreate) => post<ReceiptOut>('/purchases/receipts', body),
  update: (id: UUID, body: { version: number; date?: string; supplier_delivery_note?: string | null; lines?: { order_line_id: UUID; quantity: string }[] }) =>
    apiFetch<ReceiptOut>(`/purchases/receipts/${id}`, { method: 'PATCH', body }),
  validate: (id: UUID, version: number) => post<ReceiptOut>(`/purchases/receipts/${id}/validate`, { version }),
  cancel: (id: UUID, version: number) => post<ReceiptOut>(`/purchases/receipts/${id}/cancel`, { version }),
};

export const supplierInvoicesApi = {
  list: (p: ListParams) => apiFetch<Page<DocListItem>>('/purchases/invoices', { query: lq(p) }),
  get: (id: UUID) => apiFetch<SupplierInvoiceOut>(`/purchases/invoices/${id}`),
  create: (body: SupplierInvoiceIn) => post<SupplierInvoiceOut>('/purchases/invoices', body),
  generate: (body: SupplierInvoiceGenerate) => post<SupplierInvoiceOut>('/purchases/invoices/generate', body),
  update: (id: UUID, body: Partial<SupplierInvoiceIn> & { version: number }) =>
    apiFetch<SupplierInvoiceOut>(`/purchases/invoices/${id}`, { method: 'PATCH', body }),
  remove: (id: UUID) => apiFetch<void>(`/purchases/invoices/${id}`, { method: 'DELETE' }),
  confirm: (id: UUID, version: number) => post<SupplierInvoiceOut>(`/purchases/invoices/${id}/confirm`, { version }),
  cancel: (id: UUID, version: number, reason: string) => post<SupplierInvoiceOut>(`/purchases/invoices/${id}/cancel`, { version, reason }),
};

export const paymentsApi = {
  list: (p: ListParams) => apiFetch<Page<PaymentListItem>>('/treasury/payments', { query: lq(p) }),
  get: (id: UUID) => apiFetch<PaymentOut>(`/treasury/payments/${id}`),
  create: (body: PaymentIn) => post<PaymentOut>('/treasury/payments', body),
  cancel: (id: UUID, version: number, reason: string) => post<PaymentOut>(`/treasury/payments/${id}/cancel`, { version, reason }),
  openItems: (direction: 'inbound' | 'outbound', partner_id: UUID) =>
    apiFetch<OpenItem[]>('/treasury/open-items', { query: { direction, partner_id } }),
};

export const relatedApi = {
  get: (type: string, id: UUID) => apiFetch<RelatedOut>(`/documents/${type}/${id}/related`),
};
