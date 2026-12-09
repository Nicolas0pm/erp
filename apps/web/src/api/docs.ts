/**
 * Fachada de inventario, compras y tesorería sobre el cliente generado por Orval (`./generated`).
 * Agrupa por recurso con la forma que usan las pantallas; los tipos son los modelos generados.
 */
import { downloadUrl } from './http';
import * as g from './generated';
import type * as m from './generated/model';
import { listQuery } from './endpoints';
import type { ListParams, UUID } from './types';

export type {
  AdjustmentIn, AdjustmentListItem, AdjustmentLineIn, AdjustmentOut, DocumentLineIn as DocLineIn, KardexOut, OpenItem, PaymentIn, PaymentListItem, PaymentOut,
  PendingLine, PurchaseOrderIn, PurchaseOrderLineOut, PurchaseOrderListItem, PurchaseOrderOut, ReceiptIn as ReceiptCreate, ReceiptLineOut, ReceiptListItem,
  ReceiptOut, RelatedOut, StockMoveOut, StockRow, SupplierInvoiceGenerateIn as SupplierInvoiceGenerate, SupplierInvoiceIn, SupplierInvoiceLineOut,
  SupplierInvoiceListItem, SupplierInvoiceOut, DueDateIn,
} from './generated/model';

const lq = (p: ListParams) => listQuery(p) as never;
export const exportUrl = (path: string, p?: ListParams) => downloadUrl(`${path}/export`, p ? { ...listQuery(p), page: undefined, page_size: undefined } : undefined);

export const stockApi = {
  list: (p: ListParams) => g.listStock(lq(p)),
  moves: (p: ListParams) => g.listMoves(lq(p)),
  kardex: (productId: UUID, q: m.GetKardexParams) => g.getKardex(productId, q),
  /** Existencias de un producto en un almacén (referencia informativa del ajuste). */
  onHand: (productId: UUID, warehouseId: UUID) => g.listStock({ product_id: productId, warehouse_id: warehouseId, page_size: 1 }),
};

export const adjustmentsApi = {
  list: (p: ListParams) => g.listAdjustments(lq(p)),
  get: (id: UUID) => g.getAdjustment(id),
  create: (body: m.AdjustmentIn) => g.createAdjustment(body),
  update: (id: UUID, body: m.AdjustmentPatch) => g.updateAdjustment(id, body),
  confirm: (id: UUID, version: number) => g.confirmAdjustment(id, { version }),
  cancel: (id: UUID, version: number) => g.cancelAdjustment(id, { version }),
};

export const ordersApi = {
  list: (p: ListParams) => g.listOrders(lq(p)),
  get: (id: UUID) => g.getOrder(id),
  create: (body: m.PurchaseOrderIn) => g.createOrder(body),
  update: (id: UUID, body: m.PurchaseOrderPatch) => g.updateOrder(id, body),
  confirm: (id: UUID, version: number) => g.confirmOrder(id, { version }),
  cancel: (id: UUID, version: number, reason: string) => g.cancelOrder(id, { version, reason }),
  close: (id: UUID, version: number, reason: string) => g.closeOrder(id, { version, reason }),
  pendingLines: (id: UUID, forDoc: 'receipt' | 'invoice') => g.pendingLines(id, { for: forDoc }),
};

export const receiptsApi = {
  list: (p: ListParams) => g.listReceipts(lq(p)),
  get: (id: UUID) => g.getReceipt(id),
  create: (body: m.ReceiptIn) => g.createReceipt(body),
  update: (id: UUID, body: m.ReceiptPatch) => g.updateReceipt(id, body),
  validate: (id: UUID, version: number) => g.validateReceipt(id, { version }),
  cancel: (id: UUID, version: number) => g.cancelReceipt(id, { version }),
};

export const supplierInvoicesApi = {
  list: (p: ListParams) => g.listInvoices(lq(p)),
  get: (id: UUID) => g.getInvoice(id),
  create: (body: m.SupplierInvoiceIn) => g.createInvoice(body),
  generate: (body: m.SupplierInvoiceGenerateIn) => g.generateInvoice(body),
  update: (id: UUID, body: m.SupplierInvoicePatch) => g.updateInvoice(id, body),
  remove: (id: UUID) => g.deleteInvoice(id),
  confirm: (id: UUID, version: number) => g.confirmInvoice(id, { version }),
  cancel: (id: UUID, version: number, reason: string) => g.cancelInvoice(id, { version, reason }),
};

export const paymentsApi = {
  list: (p: ListParams) => g.listPayments(lq(p)),
  get: (id: UUID) => g.getPayment(id),
  create: (body: m.PaymentIn) => g.createPayment(body),
  cancel: (id: UUID, version: number, reason: string) => g.cancelPayment(id, { version, reason }),
  openItems: (direction: 'inbound' | 'outbound', partner_id: UUID) => g.openItems({ direction, partner_id }),
};

export const relatedApi = {
  get: (type: string, id: UUID) => g.related(type as 'purchase_order', id),
};
