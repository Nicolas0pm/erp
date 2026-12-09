"""Compras (docs/03-api.md §5): ordenes de compra, recepciones y facturas de proveedor."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse

from erp.modules.purchasing import invoices_service as inv_svc
from erp.modules.purchasing import orders_service as ord_svc
from erp.modules.purchasing import receipts_service as rec_svc
from erp.modules.purchasing.schemas import (
    PendingLine,
    PurchaseOrderIn,
    PurchaseOrderListItem,
    PurchaseOrderOut,
    PurchaseOrderPatch,
    ReasonIn,
    ReceiptIn,
    ReceiptListItem,
    ReceiptOut,
    ReceiptPatch,
    SupplierInvoiceGenerateIn,
    SupplierInvoiceIn,
    SupplierInvoiceListItem,
    SupplierInvoiceOut,
    SupplierInvoicePatch,
)
from erp.shared.csv_export import csv_response
from erp.shared.pagination import ListParams, Page, list_params, paginate
from erp.shared.schemas import VersionIn
from erp.shared.security import Principal, require

router = APIRouter(prefix="/purchases", tags=["purchasing"])
Params = Annotated[ListParams, Depends(list_params)]


OrdView = Annotated[Principal, Depends(require("purchasing.order.view"))]
OrdCreate = Annotated[Principal, Depends(require("purchasing.order.create"))]
OrdEdit = Annotated[Principal, Depends(require("purchasing.order.edit"))]
OrdApprove = Annotated[Principal, Depends(require("purchasing.order.approve"))]
OrdCancel = Annotated[Principal, Depends(require("purchasing.order.cancel"))]
OrdExport = Annotated[Principal, Depends(require("purchasing.order.export"))]
RecView = Annotated[Principal, Depends(require("purchasing.receipt.view"))]
RecCreate = Annotated[Principal, Depends(require("purchasing.receipt.create"))]
RecEdit = Annotated[Principal, Depends(require("purchasing.receipt.edit"))]
RecApprove = Annotated[Principal, Depends(require("purchasing.receipt.approve"))]
RecCancel = Annotated[Principal, Depends(require("purchasing.receipt.cancel"))]
RecExport = Annotated[Principal, Depends(require("purchasing.receipt.export"))]
InvView = Annotated[Principal, Depends(require("purchasing.invoice.view"))]
InvCreate = Annotated[Principal, Depends(require("purchasing.invoice.create"))]
InvEdit = Annotated[Principal, Depends(require("purchasing.invoice.edit"))]
InvApprove = Annotated[Principal, Depends(require("purchasing.invoice.approve"))]
InvCancel = Annotated[Principal, Depends(require("purchasing.invoice.cancel"))]
InvExport = Annotated[Principal, Depends(require("purchasing.invoice.export"))]
OrderStatus = Literal["draft", "confirmed", "received_partial", "received", "closed", "cancelled"]
DraftStatus = Literal["draft", "validated", "cancelled"]
InvoiceStatus = Literal["draft", "confirmed", "cancelled"]
PayStatus = Literal["pending", "partial", "paid", "overdue"]


# ------------------------------------------------------------------------------ ordenes de compra
def _order_filters(
    status: OrderStatus | None,
    supplier_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    expected_from: date | None,
    expected_to: date | None,
    total_from: Decimal | None,
    total_to: Decimal | None,
) -> dict[str, Any]:
    return {
        "status": status,
        "supplier_id": supplier_id,
        "date_from": date_from,
        "date_to": date_to,
        "expected_from": expected_from,
        "expected_to": expected_to,
        "total_from": total_from,
        "total_to": total_to,
    }


@router.get("/orders", response_model=Page[PurchaseOrderListItem], summary="Listar ordenes de compra")
def list_orders(
    p: OrdView,
    params: Params,
    status: OrderStatus | None = None,
    supplier_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    expected_from: date | None = None,
    expected_to: date | None = None,
    total_from: Decimal | None = None,
    total_to: Decimal | None = None,
) -> Page[PurchaseOrderListItem]:
    f = _order_filters(status, supplier_id, date_from, date_to, expected_from, expected_to, total_from, total_to)
    rows, total = paginate(p.db, ord_svc.list_stmt(params, **f), params, scalars=False)
    return Page(items=ord_svc.list_items(p.db, rows), total=total, page=params.page, page_size=params.page_size)


@router.get("/orders/export", response_class=StreamingResponse, summary="Exportar ordenes de compra (CSV)")
def export_orders(
    p: OrdExport,
    params: Params,
    status: OrderStatus | None = None,
    supplier_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    expected_from: date | None = None,
    expected_to: date | None = None,
    total_from: Decimal | None = None,
    total_to: Decimal | None = None,
) -> StreamingResponse:
    f = _order_filters(status, supplier_id, date_from, date_to, expected_from, expected_to, total_from, total_to)
    cols: list[tuple[str, Any]] = [
        ("numero", lambda r: r.PurchaseOrder.number),
        ("fecha", lambda r: r.PurchaseOrder.order_date),
        ("proveedor", lambda r: r.pname),
        ("estado", lambda r: r.PurchaseOrder.status),
        ("fecha_esperada", lambda r: r.PurchaseOrder.expected_date),
        ("total", lambda r: r.PurchaseOrder.amount_total),
    ]
    return csv_response(p.db, ord_svc.list_stmt(params, **f), cols, "ordenes_compra.csv", scalars=False)


@router.post("/orders", response_model=PurchaseOrderOut, status_code=201, summary="Crear orden de compra (borrador)")
def create_order(body: PurchaseOrderIn, p: OrdCreate) -> PurchaseOrderOut:
    return ord_svc.create_order(p, body)


@router.get("/orders/{order_id}", response_model=PurchaseOrderOut, summary="Detalle de orden de compra")
def get_order(order_id: uuid.UUID, p: OrdView) -> PurchaseOrderOut:
    return ord_svc.get_order(p.db, order_id)


@router.patch("/orders/{order_id}", response_model=PurchaseOrderOut, summary="Modificar orden en borrador")
def update_order(order_id: uuid.UUID, body: PurchaseOrderPatch, p: OrdEdit) -> PurchaseOrderOut:
    return ord_svc.update_order(p, order_id, body)


@router.post("/orders/{order_id}/confirm", response_model=PurchaseOrderOut, summary="Confirmar orden")
def confirm_order(order_id: uuid.UUID, body: VersionIn, p: OrdApprove) -> PurchaseOrderOut:
    return ord_svc.confirm_order(p, order_id, body.version)


@router.post("/orders/{order_id}/cancel", response_model=PurchaseOrderOut, summary="Anular orden")
def cancel_order(order_id: uuid.UUID, body: ReasonIn, p: OrdCancel) -> PurchaseOrderOut:
    return ord_svc.cancel_order(p, order_id, body.version, body.reason)


@router.post("/orders/{order_id}/close", response_model=PurchaseOrderOut, summary="Cerrar orden (dar por recibida)")
def close_order(order_id: uuid.UUID, body: ReasonIn, p: OrdApprove) -> PurchaseOrderOut:
    return ord_svc.close_order(p, order_id, body.version, body.reason)


@router.get(
    "/orders/{order_id}/pending-lines",
    response_model=list[PendingLine],
    summary="Lineas pendientes de recibir o facturar",
)
def pending_lines(
    order_id: uuid.UUID, p: OrdView, purpose: Annotated[Literal["receipt", "invoice"], Query(alias="for")] = "receipt"
) -> list[PendingLine]:
    return ord_svc.pending_lines(p.db, order_id, purpose)


# ------------------------------------------------------------------------------ recepciones
@router.get("/receipts", response_model=Page[ReceiptListItem], summary="Listar recepciones")
def list_receipts(
    p: RecView,
    params: Params,
    status: DraftStatus | None = None,
    supplier_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    uninvoiced_only: bool = False,
) -> Page[ReceiptListItem]:
    stmt = rec_svc.list_stmt(
        params,
        status=status,
        supplier_id=supplier_id,
        order_id=order_id,
        warehouse_id=warehouse_id,
        date_from=date_from,
        date_to=date_to,
        uninvoiced_only=uninvoiced_only,
    )
    rows, total = paginate(p.db, stmt, params, scalars=False)
    return Page(items=rec_svc.list_items(p.db, rows), total=total, page=params.page, page_size=params.page_size)


@router.get("/receipts/export", response_class=StreamingResponse, summary="Exportar recepciones (CSV)")
def export_receipts(
    p: RecExport,
    params: Params,
    status: DraftStatus | None = None,
    supplier_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    uninvoiced_only: bool = False,
) -> StreamingResponse:
    stmt = rec_svc.list_stmt(
        params,
        status=status,
        supplier_id=supplier_id,
        order_id=order_id,
        warehouse_id=warehouse_id,
        date_from=date_from,
        date_to=date_to,
        uninvoiced_only=uninvoiced_only,
    )
    cols: list[tuple[str, Any]] = [
        ("numero", lambda r: r.PurchaseReceipt.number),
        ("fecha", lambda r: r.PurchaseReceipt.receipt_date),
        ("orden", lambda r: r.onumber),
        ("proveedor", lambda r: r.pname),
        ("estado", lambda r: r.PurchaseReceipt.status),
        ("albaran_proveedor", lambda r: r.PurchaseReceipt.supplier_delivery_note),
    ]
    return csv_response(p.db, stmt, cols, "recepciones.csv", scalars=False)


@router.post("/receipts", response_model=ReceiptOut, status_code=201, summary="Crear recepcion (borrador)")
def create_receipt(body: ReceiptIn, p: RecCreate) -> ReceiptOut:
    return rec_svc.create_receipt(p, body)


@router.get("/receipts/{receipt_id}", response_model=ReceiptOut, summary="Detalle de recepcion")
def get_receipt(receipt_id: uuid.UUID, p: RecView) -> ReceiptOut:
    return rec_svc.get_receipt(p.db, receipt_id)


@router.patch("/receipts/{receipt_id}", response_model=ReceiptOut, summary="Modificar recepcion en borrador")
def update_receipt(receipt_id: uuid.UUID, body: ReceiptPatch, p: RecEdit) -> ReceiptOut:
    return rec_svc.update_receipt(p, receipt_id, body)


@router.post("/receipts/{receipt_id}/validate", response_model=ReceiptOut, summary="Validar recepcion (entra stock)")
def validate_receipt(receipt_id: uuid.UUID, body: VersionIn, p: RecApprove) -> ReceiptOut:
    return rec_svc.validate_receipt(p, receipt_id, body.version)


@router.post("/receipts/{receipt_id}/cancel", response_model=ReceiptOut, summary="Anular recepcion en borrador")
def cancel_receipt(receipt_id: uuid.UUID, body: VersionIn, p: RecCancel) -> ReceiptOut:
    return rec_svc.cancel_receipt(p, receipt_id, body.version)


# ------------------------------------------------------------------------------ facturas de proveedor
def _invoice_filters(
    status: InvoiceStatus | None,
    payment_status: PayStatus | None,
    supplier_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    due_from: date | None,
    due_to: date | None,
    total_from: Decimal | None,
    total_to: Decimal | None,
) -> dict[str, Any]:
    return {
        "status": status,
        "payment_status": payment_status,
        "supplier_id": supplier_id,
        "date_from": date_from,
        "date_to": date_to,
        "due_from": due_from,
        "due_to": due_to,
        "total_from": total_from,
        "total_to": total_to,
    }


@router.get("/invoices", response_model=Page[SupplierInvoiceListItem], summary="Listar facturas de proveedor")
def list_invoices(
    p: InvView,
    params: Params,
    status: InvoiceStatus | None = None,
    payment_status: PayStatus | None = None,
    supplier_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    total_from: Decimal | None = None,
    total_to: Decimal | None = None,
) -> Page[SupplierInvoiceListItem]:
    f = _invoice_filters(
        status, payment_status, supplier_id, date_from, date_to, due_from, due_to, total_from, total_to
    )
    rows, total = paginate(p.db, inv_svc.list_stmt(params, p.db, **f), params, scalars=False)
    return Page(items=inv_svc.list_items(p.db, rows), total=total, page=params.page, page_size=params.page_size)


@router.get("/invoices/export", response_class=StreamingResponse, summary="Exportar facturas de proveedor (CSV)")
def export_invoices(
    p: InvExport,
    params: Params,
    status: InvoiceStatus | None = None,
    payment_status: PayStatus | None = None,
    supplier_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    total_from: Decimal | None = None,
    total_to: Decimal | None = None,
) -> StreamingResponse:
    f = _invoice_filters(
        status, payment_status, supplier_id, date_from, date_to, due_from, due_to, total_from, total_to
    )
    cols: list[tuple[str, Any]] = [
        ("numero_interno", lambda r: r.SupplierInvoice.number),
        ("numero_proveedor", lambda r: r.SupplierInvoice.supplier_invoice_number),
        ("fecha", lambda r: r.SupplierInvoice.invoice_date),
        ("vencimiento", lambda r: r.SupplierInvoice.due_date),
        ("proveedor", lambda r: r.pname),
        ("estado", lambda r: r.SupplierInvoice.status),
        ("total", lambda r: r.SupplierInvoice.amount_total),
        ("pendiente", lambda r: r.SupplierInvoice.amount_residual),
    ]
    return csv_response(p.db, inv_svc.list_stmt(params, p.db, **f), cols, "facturas_proveedor.csv", scalars=False)


@router.post(
    "/invoices", response_model=SupplierInvoiceOut, status_code=201, summary="Crear factura de proveedor (borrador)"
)
def create_invoice(body: SupplierInvoiceIn, p: InvCreate) -> SupplierInvoiceOut:
    return inv_svc.create_invoice(p, body)


@router.post(
    "/invoices/generate",
    response_model=SupplierInvoiceOut,
    status_code=201,
    summary="Generar factura desde orden o recepcion",
)
def generate_invoice(body: SupplierInvoiceGenerateIn, p: InvCreate) -> SupplierInvoiceOut:
    return inv_svc.generate_invoice(p, body)


@router.get("/invoices/{invoice_id}", response_model=SupplierInvoiceOut, summary="Detalle de factura de proveedor")
def get_invoice(invoice_id: uuid.UUID, p: InvView) -> SupplierInvoiceOut:
    return inv_svc.get_invoice(p.db, invoice_id)


@router.patch("/invoices/{invoice_id}", response_model=SupplierInvoiceOut, summary="Modificar factura en borrador")
def update_invoice(invoice_id: uuid.UUID, body: SupplierInvoicePatch, p: InvEdit) -> SupplierInvoiceOut:
    return inv_svc.update_invoice(p, invoice_id, body)


@router.delete("/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Borrar factura en borrador")
def delete_invoice(invoice_id: uuid.UUID, p: InvEdit) -> Response:
    inv_svc.delete_invoice(p, invoice_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/invoices/{invoice_id}/confirm", response_model=SupplierInvoiceOut, summary="Confirmar factura (inmutable)"
)
def confirm_invoice(invoice_id: uuid.UUID, body: VersionIn, p: InvApprove) -> SupplierInvoiceOut:
    return inv_svc.confirm_invoice(p, invoice_id, body.version)


@router.post(
    "/invoices/{invoice_id}/cancel", response_model=SupplierInvoiceOut, summary="Anular factura confirmada sin pagos"
)
def cancel_invoice(invoice_id: uuid.UUID, body: ReasonIn, p: InvCancel) -> SupplierInvoiceOut:
    return inv_svc.cancel_invoice(p, invoice_id, body.version, body.reason)
