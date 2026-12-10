/**
 * Fachada de ventas, dashboard e informes sobre el cliente generado por Orval (`./generated`).
 * Agrupa por recurso con la forma que usan las pantallas; los tipos son los modelos generados.
 */
import { downloadUrl } from './http';
import * as g from './generated';
import type * as m from './generated/model';
import { listQuery } from './endpoints';
import type { ListParams, UUID } from './types';

export type {
  CreditNoteIn, DeliveryIn as DeliveryCreate, DeliveryListItem, DeliveryOut, InvoiceGenerateIn as InvoiceGenerate, InvoiceIn as SalesInvoiceIn, InvoiceLineOut as SalesInvoiceLineOut,
  InvoiceListItem as SalesInvoiceListItem, InvoiceOut as SalesInvoiceOut, InvoicePayment as InvoicePaymentRow, KpiOut, OrderIn as SalesOrderIn, OrderLineOut as SalesOrderLineOut,
  OrderListItem as SalesOrderListItem, OrderOut as SalesOrderOut, OrderPendingLine as SalesPendingLine, QuoteIn, QuoteListItem, QuoteOut, SalesReportOut, SalesReportRow, AgingOut, AgingRow,
  CustomerSummaryOut,
} from './generated/model';
export type { DocumentLineIn as DocLineIn, DocumentLineOut as DocLineOut } from './generated/model';

const lq = (p: ListParams) => listQuery(p) as never;

export const quotesApi = {
  list: (p: ListParams) => g.listQuotes(lq(p)),
  get: (id: UUID) => g.getQuote(id),
  create: (body: m.QuoteIn) => g.createQuote(body),
  update: (id: UUID, body: m.QuotePatch) => g.updateQuote(id, body),
  send: (id: UUID, version: number) => g.sendQuote(id, { version }),
  accept: (id: UUID, version: number) => g.acceptQuote(id, { version }),
  reject: (id: UUID, version: number, reason?: string) => g.rejectQuote(id, { version, reason }),
  reopen: (id: UUID, version: number, valid_until: string) => g.reopenQuote(id, { version, valid_until }),
  cancel: (id: UUID, version: number) => g.cancelQuote(id, { version }),
  convert: (id: UUID, body: m.QuoteConvertIn) => g.convertQuote(id, body),
  duplicate: (id: UUID) => g.duplicateQuote(id),
  pdfUrl: (id: UUID) => downloadUrl(`/sales/quotes/${id}/pdf`),
};

export const salesOrdersApi = {
  list: (p: ListParams) => g.salesListOrders(lq(p)),
  get: (id: UUID) => g.salesGetOrder(id),
  create: (body: m.OrderIn) => g.salesCreateOrder(body),
  update: (id: UUID, body: m.OrderPatch) => g.salesUpdateOrder(id, body),
  confirm: (id: UUID, version: number) => g.salesConfirmOrder(id, { version }),
  cancel: (id: UUID, version: number, reason: string) => g.salesCancelOrder(id, { version, reason }),
  reserve: (id: UUID, version: number) => g.reserveOrder(id, { version }),
  pendingLines: (id: UUID, forDoc: 'delivery' | 'invoice') => g.orderPendingLines(id, { for: forDoc }),
  pdfUrl: (id: UUID) => downloadUrl(`/sales/orders/${id}/pdf`),
};

export const deliveriesApi = {
  list: (p: ListParams) => g.listDeliveries(lq(p)),
  get: (id: UUID) => g.getDelivery(id),
  create: (body: m.DeliveryIn) => g.createDelivery(body),
  update: (id: UUID, body: m.DeliveryPatch) => g.updateDelivery(id, body),
  validate: (id: UUID, version: number) => g.validateDelivery(id, { version }),
  cancel: (id: UUID, version: number) => g.cancelDelivery(id, { version }),
  pdfUrl: (id: UUID, prices = false) => downloadUrl(`/sales/deliveries/${id}/pdf`, prices ? { prices: true } : undefined),
};

export const salesInvoicesApi = {
  list: (p: ListParams) => g.salesListInvoices(lq(p)),
  get: (id: UUID) => g.salesGetInvoice(id),
  create: (body: m.InvoiceIn) => g.salesCreateInvoice(body),
  generate: (body: m.InvoiceGenerateIn) => g.generateInvoices(body),
  update: (id: UUID, body: m.InvoicePatch) => g.salesUpdateInvoice(id, body),
  remove: (id: UUID) => g.salesDeleteInvoice(id),
  confirm: (id: UUID, version: number, series_id?: UUID) => g.salesConfirmInvoice(id, { version, series_id }),
  creditNote: (id: UUID, body: m.CreditNoteIn) => g.createCreditNote(id, body),
  payments: (id: UUID) => g.invoicePayments(id),
  pdfUrl: (id: UUID) => downloadUrl(`/sales/invoices/${id}/pdf`),
};

export const customerApi = { summary: (id: UUID) => g.customerSummary(id) };

export const reportingApi = {
  dashboard: () => g.dashboard(),
  sales: (q: m.SalesReportParams) => g.salesReport(q),
  aging: (as_of?: string) => g.receivablesAging({ as_of }),
};
