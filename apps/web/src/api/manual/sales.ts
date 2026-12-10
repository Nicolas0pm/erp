/**
 * TIPOS Y CLIENTE MANUALES de ventas, dashboard e informes (Fase C), según docs/03-api.md §4 y §7 y los esquemas
 * Pydantic de apps/api/src/erp/modules/sales (aún sin rutas en openapi.json).
 * Aislados aquí a propósito: al publicarse las rutas /sales, se regenera Orval y este fichero se elimina.
 */
import { apiFetch, downloadUrl, type QueryValue } from '../http';
import { listQuery } from '../endpoints';
import type { ListParams, UUID } from '../types';
import type { DocLineIn } from '../docs';
import type { PartnerSnapshot, RelatedDocRef, Totals, UserRef, WarehouseRef } from '../generated/model';

type Decimal = string;
type ISODate = string;
export type { DocLineIn };

export interface Page<T> { items: T[]; total: number; page: number; page_size: number }
export interface TaxLine { tax_id: UUID; name: string; rate: Decimal }
export interface DocLineOut {
  id: UUID;
  product_id: UUID | null;
  description: string;
  quantity: Decimal;
  uom_id: UUID;
  unit_price: Decimal;
  discount_percent: Decimal;
  tax_ids: UUID[];
  sequence: number;
  line_subtotal: Decimal;
  line_total: Decimal;
  taxes: TaxLine[];
}
interface CommercialDocOut {
  id: UUID;
  number: string | null;
  status: string;
  version: number;
  partner_id: UUID;
  date: ISODate;
  currency_code: string;
  prices_include_tax: boolean;
  payment_term_id: UUID | null;
  payment_method_id: UUID | null;
  notes: string | null;
  internal_notes: string | null;
  partner: PartnerSnapshot;
  totals: Totals;
  related: RelatedDocRef[];
}
export interface CommercialHeaderIn {
  partner_id: UUID;
  date?: ISODate | null;
  prices_include_tax?: boolean | null;
  payment_term_id?: UUID | null;
  payment_method_id?: UUID | null;
  notes?: string | null;
  internal_notes?: string | null;
}
export interface DocListItem {
  id: UUID;
  number: string | null;
  status: string;
  date: ISODate;
  partner: { id: UUID; code: string; name: string };
  total: Decimal;
  currency_code: string;
  version: number;
}

// ----- Presupuestos -----
export interface QuoteIn extends CommercialHeaderIn { valid_until: ISODate; salesperson_id?: UUID | null; lines: DocLineIn[] }
export interface QuoteOut extends CommercialDocOut {
  valid_until: ISODate;
  effective_status: string;
  order_id: UUID | null;
  reject_reason: string | null;
  salesperson: UserRef | null;
  lines: DocLineOut[];
}
export interface QuoteListItem extends DocListItem { valid_until: ISODate; effective_status: string; salesperson: UserRef | null }

// ----- Pedidos -----
export interface SalesOrderIn extends CommercialHeaderIn { warehouse_id: UUID; promised_date?: ISODate | null; salesperson_id?: UUID | null; lines: DocLineIn[] }
export interface SalesOrderLineOut extends DocLineOut {
  qty_delivered: Decimal; qty_invoiced: Decimal; qty_reserved: Decimal; quote_line_id: UUID | null; deliverable: boolean;
}
export interface SalesOrderOut extends Omit<CommercialDocOut, never> {
  warehouse: WarehouseRef;
  promised_date: ISODate | null;
  quote_id: UUID | null;
  delivery_status: 'pending' | 'partial' | 'delivered';
  invoice_status: 'pending' | 'partial' | 'invoiced';
  cancel_reason: string | null;
  salesperson: UserRef | null;
  lines: SalesOrderLineOut[];
}
export interface SalesOrderListItem extends DocListItem {
  warehouse: WarehouseRef;
  promised_date: ISODate | null;
  delivery_status: 'pending' | 'partial' | 'delivered';
  invoice_status: 'pending' | 'partial' | 'invoiced';
  salesperson: UserRef | null;
}
export interface SalesPendingLine {
  order_line_id: UUID; product_id: UUID | null; sku: string | null; description: string; uom_id: UUID;
  ordered: Decimal; delivered: Decimal; invoiced: Decimal; pending: Decimal; reserved: Decimal;
}

// ----- Albaranes -----
export interface DeliveryLineOut {
  id: UUID; order_line_id: UUID; product: { id: UUID; sku: string; name: string; uom_code?: string }; description: string;
  quantity: Decimal; uom: { id: UUID; code: string }; unit_cost?: Decimal | null;
}
export interface DeliveryOut {
  id: UUID; number: string; status: string; date: ISODate; order: RelatedDocRef; partner: PartnerSnapshot; warehouse: WarehouseRef;
  notes: string | null; validated_at: string | null; lines: DeliveryLineOut[]; related: RelatedDocRef[]; version: number;
}
export interface DeliveryListItem {
  id: UUID; number: string; status: string; date: ISODate; order_id: UUID; order_number: string; partner_id: UUID; partner_name: string;
  warehouse: WarehouseRef; version: number;
}
export interface DeliveryCreate { order_id: UUID; warehouse_id?: UUID; date?: ISODate; notes?: string | null; lines?: { order_line_id: UUID; quantity: Decimal }[] }

// ----- Facturas de venta -----
export interface InvoiceLineIn extends DocLineIn { order_line_id?: UUID | null; delivery_line_id?: UUID | null }
export interface SalesInvoiceIn extends CommercialHeaderIn { series_id?: UUID | null; due_date_override?: ISODate | null; salesperson_id?: UUID | null; lines: InvoiceLineIn[] }
export interface SalesInvoiceLineOut extends DocLineOut { order_line_id: UUID | null; delivery_line_id: UUID | null; rectified_line_id: UUID | null }
export interface InvoiceInstallment { due_date: ISODate; amount: Decimal; amount_paid: Decimal }
export type PaymentStatus = 'pending' | 'partial' | 'paid' | 'overdue';
export interface SalesInvoiceOut extends CommercialDocOut {
  type: 'invoice' | 'credit_note';
  series: { id: UUID; code: string } | null;
  fiscal_year_code: string | null;
  rectified_invoice: RelatedDocRef | null;
  credit_reason: string | null;
  confirmed_at: string | null;
  due_date: ISODate | null;
  installments: InvoiceInstallment[];
  amount_paid: Decimal;
  amount_credited: Decimal;
  amount_residual: Decimal;
  payment_status: PaymentStatus;
  salesperson: UserRef | null;
  lines: SalesInvoiceLineOut[];
}
export interface SalesInvoiceListItem extends DocListItem {
  type: 'invoice' | 'credit_note';
  due_date: ISODate | null;
  payment_status: PaymentStatus;
  amount_residual: Decimal;
  salesperson: UserRef | null;
}
export interface InvoiceGenerate {
  source_type: 'order' | 'delivery';
  source_ids: UUID[];
  invoice_policy?: 'delivered' | 'ordered';
  lines?: { source_line_id: UUID; quantity: Decimal }[];
  group_by_customer: boolean;
  date?: ISODate;
  series_id?: UUID;
}
export interface CreditNoteIn { reason: string; mode: 'full' | 'partial'; lines?: { invoice_line_id: UUID; quantity: Decimal; unit_price?: Decimal }[] }
export interface InvoicePaymentRow { payment: RelatedDocRef; amount: Decimal; date: ISODate }

// ----- Dashboard e informes (03 §7) -----
export interface KpiOut {
  key: string;
  value: Decimal;
  previous_value?: Decimal | null;
  unit: 'currency' | 'count';
  currency_code?: string | null;
  computed_at: string;
  definition_key: string;
  link?: string | null;
}
export interface SalesReportRow { key_id: UUID | null; key_code: string | null; key_name: string; quantity?: Decimal | null; invoice_count: number; net_amount: Decimal }
export interface SalesReportOut { rows: SalesReportRow[]; totals: { net_amount: Decimal; invoice_count: number }; currency_code: string; generated_at: string }

const post = <T>(path: string, body?: unknown) => apiFetch<T>(path, { method: 'POST', body });
const lq = (p: ListParams) => listQuery(p);

export const quotesApi = {
  list: (p: ListParams) => apiFetch<Page<QuoteListItem>>('/sales/quotes', { query: lq(p) }),
  get: (id: UUID) => apiFetch<QuoteOut>(`/sales/quotes/${id}`),
  create: (body: QuoteIn) => post<QuoteOut>('/sales/quotes', body),
  update: (id: UUID, body: Partial<QuoteIn> & { version: number }) => apiFetch<QuoteOut>(`/sales/quotes/${id}`, { method: 'PATCH', body }),
  send: (id: UUID, version: number) => post<QuoteOut>(`/sales/quotes/${id}/send`, { version }),
  accept: (id: UUID, version: number) => post<QuoteOut>(`/sales/quotes/${id}/accept`, { version }),
  reject: (id: UUID, version: number, reason?: string) => post<QuoteOut>(`/sales/quotes/${id}/reject`, { version, reason }),
  reopen: (id: UUID, version: number, valid_until: ISODate) => post<QuoteOut>(`/sales/quotes/${id}/reopen`, { version, valid_until }),
  cancel: (id: UUID, version: number) => post<QuoteOut>(`/sales/quotes/${id}/cancel`, { version }),
  convert: (id: UUID, body: { version: number; warehouse_id?: UUID; promised_date?: ISODate }) => post<SalesOrderOut>(`/sales/quotes/${id}/convert-to-order`, body),
  duplicate: (id: UUID) => post<QuoteOut>(`/sales/quotes/${id}/duplicate`),
  pdfUrl: (id: UUID) => downloadUrl(`/sales/quotes/${id}/pdf`),
};

export const salesOrdersApi = {
  list: (p: ListParams) => apiFetch<Page<SalesOrderListItem>>('/sales/orders', { query: lq(p) }),
  get: (id: UUID) => apiFetch<SalesOrderOut>(`/sales/orders/${id}`),
  create: (body: SalesOrderIn) => post<SalesOrderOut>('/sales/orders', body),
  update: (id: UUID, body: Partial<SalesOrderIn> & { version: number }) => apiFetch<SalesOrderOut>(`/sales/orders/${id}`, { method: 'PATCH', body }),
  confirm: (id: UUID, version: number) => post<SalesOrderOut>(`/sales/orders/${id}/confirm`, { version }),
  cancel: (id: UUID, version: number, reason: string) => post<SalesOrderOut>(`/sales/orders/${id}/cancel`, { version, reason }),
  reserve: (id: UUID, version: number) => post<SalesOrderOut>(`/sales/orders/${id}/reserve`, { version }),
  pendingLines: (id: UUID, forDoc: 'delivery' | 'invoice') => apiFetch<SalesPendingLine[]>(`/sales/orders/${id}/pending-lines`, { query: { for: forDoc } }),
  pdfUrl: (id: UUID) => downloadUrl(`/sales/orders/${id}/pdf`),
};

export const deliveriesApi = {
  list: (p: ListParams) => apiFetch<Page<DeliveryListItem>>('/sales/deliveries', { query: lq(p) }),
  get: (id: UUID) => apiFetch<DeliveryOut>(`/sales/deliveries/${id}`),
  create: (body: DeliveryCreate) => post<DeliveryOut>('/sales/deliveries', body),
  update: (id: UUID, body: { version: number; date?: ISODate; notes?: string | null; lines?: { order_line_id: UUID; quantity: Decimal }[] }) =>
    apiFetch<DeliveryOut>(`/sales/deliveries/${id}`, { method: 'PATCH', body }),
  validate: (id: UUID, version: number) => post<DeliveryOut>(`/sales/deliveries/${id}/validate`, { version }),
  cancel: (id: UUID, version: number) => post<DeliveryOut>(`/sales/deliveries/${id}/cancel`, { version }),
  pdfUrl: (id: UUID, prices = false) => downloadUrl(`/sales/deliveries/${id}/pdf`, prices ? { prices: true } : undefined),
};

export const salesInvoicesApi = {
  list: (p: ListParams) => apiFetch<Page<SalesInvoiceListItem>>('/sales/invoices', { query: lq(p) }),
  get: (id: UUID) => apiFetch<SalesInvoiceOut>(`/sales/invoices/${id}`),
  create: (body: SalesInvoiceIn) => post<SalesInvoiceOut>('/sales/invoices', body),
  generate: (body: InvoiceGenerate) => post<SalesInvoiceOut[]>('/sales/invoices/generate', body),
  update: (id: UUID, body: Partial<SalesInvoiceIn> & { version: number }) => apiFetch<SalesInvoiceOut>(`/sales/invoices/${id}`, { method: 'PATCH', body }),
  remove: (id: UUID) => apiFetch<void>(`/sales/invoices/${id}`, { method: 'DELETE' }),
  confirm: (id: UUID, version: number) => post<SalesInvoiceOut>(`/sales/invoices/${id}/confirm`, { version }),
  creditNote: (id: UUID, body: CreditNoteIn) => post<SalesInvoiceOut>(`/sales/invoices/${id}/credit-note`, body),
  payments: (id: UUID) => apiFetch<InvoicePaymentRow[]>(`/sales/invoices/${id}/payments`),
  pdfUrl: (id: UUID) => downloadUrl(`/sales/invoices/${id}/pdf`),
};

export const reportingApi = {
  dashboard: () => apiFetch<{ kpis: KpiOut[] }>('/dashboard'),
  sales: (q: Record<string, QueryValue>) => apiFetch<SalesReportOut>('/reports/sales', { query: q }),
};
