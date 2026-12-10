"""Ventas (docs/03-api.md §4): presupuestos, pedidos, albaranes, facturas y rectificativas."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse

from erp.modules.sales import deliveries_service as del_svc
from erp.modules.sales import invoices_service as inv_svc
from erp.modules.sales import orders_service as ord_svc
from erp.modules.sales import pdf_service as pdf
from erp.modules.sales import quotes_service as quo_svc
from erp.modules.sales.schemas import (
    ConfirmInvoiceIn,
    CreditNoteIn,
    DeliveryIn,
    DeliveryListItem,
    DeliveryOut,
    DeliveryPatch,
    InvoiceGenerateIn,
    InvoiceIn,
    InvoiceListItem,
    InvoiceOut,
    InvoicePatch,
    InvoicePayment,
    OrderIn,
    OrderListItem,
    OrderOut,
    OrderPatch,
    OrderPendingLine,
    QuoteConvertIn,
    QuoteIn,
    QuoteListItem,
    QuoteOut,
    QuotePatch,
    QuoteRejectIn,
    QuoteReopenIn,
    ReasonIn,
)
from erp.shared.csv_export import csv_response
from erp.shared.pagination import ListParams, Page, list_params, paginate
from erp.shared.schemas import VersionIn
from erp.shared.security import Principal, require

router = APIRouter(prefix="/sales", tags=["sales"])
Params = Annotated[ListParams, Depends(list_params)]
QView = Annotated[Principal, Depends(require("sales.quote.view"))]
QCreate = Annotated[Principal, Depends(require("sales.quote.create"))]
QEdit = Annotated[Principal, Depends(require("sales.quote.edit"))]
QCancel = Annotated[Principal, Depends(require("sales.quote.cancel"))]
QExport = Annotated[Principal, Depends(require("sales.quote.export"))]
OView = Annotated[Principal, Depends(require("sales.order.view"))]
OCreate = Annotated[Principal, Depends(require("sales.order.create"))]
OEdit = Annotated[Principal, Depends(require("sales.order.edit"))]
OApprove = Annotated[Principal, Depends(require("sales.order.approve"))]
OCancel = Annotated[Principal, Depends(require("sales.order.cancel"))]
OExport = Annotated[Principal, Depends(require("sales.order.export"))]
DView = Annotated[Principal, Depends(require("sales.delivery.view"))]
DCreate = Annotated[Principal, Depends(require("sales.delivery.create"))]
DEdit = Annotated[Principal, Depends(require("sales.delivery.edit"))]
DApprove = Annotated[Principal, Depends(require("sales.delivery.approve"))]
DCancel = Annotated[Principal, Depends(require("sales.delivery.cancel"))]
DExport = Annotated[Principal, Depends(require("sales.delivery.export"))]
IView = Annotated[Principal, Depends(require("sales.invoice.view"))]
ICreate = Annotated[Principal, Depends(require("sales.invoice.create"))]
IEdit = Annotated[Principal, Depends(require("sales.invoice.edit"))]
IApprove = Annotated[Principal, Depends(require("sales.invoice.approve"))]
IExport = Annotated[Principal, Depends(require("sales.invoice.export"))]
PDF_RESPONSE: dict[int | str, dict[str, Any]] = {200: {"content": {"application/pdf": {}}, "description": "PDF"}}


def _pdf(data: bytes, name: str) -> Response:
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


# ------------------------------------------------------------------------------ presupuestos
QStatus = Literal["draft", "sent", "accepted", "rejected", "cancelled", "expired"]


@router.get("/quotes", response_model=Page[QuoteListItem], summary="Listar presupuestos")
def list_quotes(
    p: QView,
    params: Params,
    status: QStatus | None = None,
    customer_id: uuid.UUID | None = None,
    salesperson_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    total_from: Decimal | None = None,
    total_to: Decimal | None = None,
) -> Page[QuoteListItem]:
    stmt = quo_svc.list_stmt(
        p.db,
        params,
        status=status,
        customer_id=customer_id,
        salesperson_id=salesperson_id,
        date_from=date_from,
        date_to=date_to,
        total_from=total_from,
        total_to=total_to,
    )
    rows, total = paginate(p.db, stmt, params, scalars=False)
    return Page(items=quo_svc.list_items(p.db, rows), total=total, page=params.page, page_size=params.page_size)


@router.get("/quotes/export", response_class=StreamingResponse, summary="Exportar presupuestos (CSV)")
def export_quotes(
    p: QExport,
    params: Params,
    status: QStatus | None = None,
    customer_id: uuid.UUID | None = None,
    salesperson_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    total_from: Decimal | None = None,
    total_to: Decimal | None = None,
) -> StreamingResponse:
    stmt = quo_svc.list_stmt(
        p.db,
        params,
        status=status,
        customer_id=customer_id,
        salesperson_id=salesperson_id,
        date_from=date_from,
        date_to=date_to,
        total_from=total_from,
        total_to=total_to,
    )
    cols: list[tuple[str, Any]] = [
        ("numero", lambda r: r.SalesQuote.number),
        ("fecha", lambda r: r.SalesQuote.quote_date),
        ("valido_hasta", lambda r: r.SalesQuote.valid_until),
        ("cliente", lambda r: r.pname),
        ("estado", lambda r: r.SalesQuote.status),
        ("total", lambda r: r.SalesQuote.amount_total),
    ]
    return csv_response(p.db, stmt, cols, "presupuestos.csv", scalars=False)


@router.post("/quotes", response_model=QuoteOut, status_code=201, summary="Crear presupuesto")
def create_quote(body: QuoteIn, p: QCreate) -> QuoteOut:
    return quo_svc.create_quote(p, body)


@router.get("/quotes/{quote_id}", response_model=QuoteOut, summary="Detalle de presupuesto")
def get_quote(quote_id: uuid.UUID, p: QView) -> QuoteOut:
    return quo_svc.get_quote(p.db, quote_id)


@router.patch("/quotes/{quote_id}", response_model=QuoteOut, summary="Modificar presupuesto")
def update_quote(quote_id: uuid.UUID, body: QuotePatch, p: QEdit) -> QuoteOut:
    return quo_svc.update_quote(p, quote_id, body)


@router.post("/quotes/{quote_id}/send", response_model=QuoteOut, summary="Marcar presupuesto como enviado")
def send_quote(quote_id: uuid.UUID, body: VersionIn, p: QEdit) -> QuoteOut:
    return quo_svc.send_quote(p, quote_id, body.version)


@router.post("/quotes/{quote_id}/accept", response_model=QuoteOut, summary="Aceptar presupuesto")
def accept_quote(quote_id: uuid.UUID, body: VersionIn, p: QEdit) -> QuoteOut:
    return quo_svc.accept_quote(p, quote_id, body.version)


@router.post("/quotes/{quote_id}/reject", response_model=QuoteOut, summary="Rechazar presupuesto")
def reject_quote(quote_id: uuid.UUID, body: QuoteRejectIn, p: QEdit) -> QuoteOut:
    return quo_svc.reject_quote(p, quote_id, body.version, body.reason)


@router.post("/quotes/{quote_id}/reopen", response_model=QuoteOut, summary="Reabrir presupuesto con nueva validez")
def reopen_quote(quote_id: uuid.UUID, body: QuoteReopenIn, p: QEdit) -> QuoteOut:
    return quo_svc.reopen_quote(p, quote_id, body.version, body.valid_until)


@router.post("/quotes/{quote_id}/cancel", response_model=QuoteOut, summary="Anular presupuesto")
def cancel_quote(quote_id: uuid.UUID, body: VersionIn, p: QCancel) -> QuoteOut:
    return quo_svc.cancel_quote(p, quote_id, body.version)


@router.post(
    "/quotes/{quote_id}/convert-to-order", response_model=OrderOut, status_code=201, summary="Convertir en pedido"
)
def convert_quote(quote_id: uuid.UUID, body: QuoteConvertIn, p: OCreate) -> OrderOut:
    return ord_svc.convert_quote(p, quote_id, body)


@router.post("/quotes/{quote_id}/duplicate", response_model=QuoteOut, status_code=201, summary="Duplicar presupuesto")
def duplicate_quote(quote_id: uuid.UUID, p: QCreate) -> QuoteOut:
    return quo_svc.duplicate_quote(p, quote_id)


@router.get("/quotes/{quote_id}/pdf", response_class=Response, responses=PDF_RESPONSE, summary="PDF del presupuesto")
def quote_pdf(quote_id: uuid.UUID, p: QView) -> Response:
    q = quo_svc.get_quote(p.db, quote_id)
    return _pdf(pdf.quote_pdf(p.db, q), f"presupuesto-{q.number}.pdf")


# ------------------------------------------------------------------------------ pedidos
OStatus = Literal["draft", "confirmed", "closed", "cancelled"]
DStatus = Literal["pending", "partial", "delivered"]
IStatus = Literal["pending", "partial", "invoiced"]


@router.get("/orders", response_model=Page[OrderListItem], summary="Listar pedidos de venta")
def sales_list_orders(
    p: OView,
    params: Params,
    status: OStatus | None = None,
    delivery_status: DStatus | None = None,
    invoice_status: IStatus | None = None,
    customer_id: uuid.UUID | None = None,
    salesperson_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    promised_from: date | None = None,
    promised_to: date | None = None,
    total_from: Decimal | None = None,
    total_to: Decimal | None = None,
) -> Page[OrderListItem]:
    stmt = ord_svc.list_stmt(
        params,
        status=status,
        delivery_status=delivery_status,
        invoice_status=invoice_status,
        customer_id=customer_id,
        salesperson_id=salesperson_id,
        date_from=date_from,
        date_to=date_to,
        promised_from=promised_from,
        promised_to=promised_to,
        total_from=total_from,
        total_to=total_to,
    )
    rows, total = paginate(p.db, stmt, params, scalars=False)
    return Page(items=ord_svc.list_items(p.db, rows), total=total, page=params.page, page_size=params.page_size)


@router.get("/orders/export", response_class=StreamingResponse, summary="Exportar pedidos (CSV)")
def sales_export_orders(
    p: OExport,
    params: Params,
    status: OStatus | None = None,
    delivery_status: DStatus | None = None,
    invoice_status: IStatus | None = None,
    customer_id: uuid.UUID | None = None,
    salesperson_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    promised_from: date | None = None,
    promised_to: date | None = None,
    total_from: Decimal | None = None,
    total_to: Decimal | None = None,
) -> StreamingResponse:
    stmt = ord_svc.list_stmt(
        params,
        status=status,
        delivery_status=delivery_status,
        invoice_status=invoice_status,
        customer_id=customer_id,
        salesperson_id=salesperson_id,
        date_from=date_from,
        date_to=date_to,
        promised_from=promised_from,
        promised_to=promised_to,
        total_from=total_from,
        total_to=total_to,
    )
    cols: list[tuple[str, Any]] = [
        ("numero", lambda r: r.SalesOrder.number),
        ("fecha", lambda r: r.SalesOrder.order_date),
        ("cliente", lambda r: r.pname),
        ("estado", lambda r: r.SalesOrder.status),
        ("entrega", lambda r: r.SalesOrder.delivery_status),
        ("facturacion", lambda r: r.SalesOrder.invoice_status),
        ("total", lambda r: r.SalesOrder.amount_total),
    ]
    return csv_response(p.db, stmt, cols, "pedidos.csv", scalars=False)


@router.post("/orders", response_model=OrderOut, status_code=201, summary="Crear pedido (borrador)")
def sales_create_order(body: OrderIn, p: OCreate) -> OrderOut:
    return ord_svc.create_order(p, body)


@router.get("/orders/{order_id}", response_model=OrderOut, summary="Detalle de pedido")
def sales_get_order(order_id: uuid.UUID, p: OView) -> OrderOut:
    return ord_svc.get_order(p.db, order_id)


@router.patch("/orders/{order_id}", response_model=OrderOut, summary="Modificar pedido en borrador")
def sales_update_order(order_id: uuid.UUID, body: OrderPatch, p: OEdit) -> OrderOut:
    return ord_svc.update_order(p, order_id, body)


@router.post("/orders/{order_id}/confirm", response_model=OrderOut, summary="Confirmar pedido y reservar stock")
def sales_confirm_order(order_id: uuid.UUID, body: VersionIn, p: OApprove) -> OrderOut:
    return ord_svc.confirm_order(p, order_id, body.version)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut, summary="Anular pedido (libera reservas)")
def sales_cancel_order(order_id: uuid.UUID, body: ReasonIn, p: OCancel) -> OrderOut:
    return ord_svc.cancel_order(p, order_id, body.version, body.reason)


@router.post("/orders/{order_id}/reserve", response_model=OrderOut, summary="Reintentar reservas pendientes")
def reserve_order(order_id: uuid.UUID, body: VersionIn, p: OEdit) -> OrderOut:
    return ord_svc.reserve_order(p, order_id, body.version)


@router.get("/orders/{order_id}/pending-lines", response_model=list[OrderPendingLine], summary="Lineas pendientes")
def order_pending_lines(
    order_id: uuid.UUID, p: OView, purpose: Annotated[Literal["delivery", "invoice"], Query(alias="for")] = "delivery"
) -> list[OrderPendingLine]:
    return ord_svc.pending_lines(p.db, order_id, purpose)


@router.get("/orders/{order_id}/pdf", response_class=Response, responses=PDF_RESPONSE, summary="PDF del pedido")
def order_pdf(order_id: uuid.UUID, p: OView) -> Response:
    o = ord_svc.get_order(p.db, order_id)
    return _pdf(pdf.order_pdf(p.db, o), f"pedido-{o.number}.pdf")


# ------------------------------------------------------------------------------ albaranes
DelStatus = Literal["draft", "validated", "cancelled"]


@router.get("/deliveries", response_model=Page[DeliveryListItem], summary="Listar albaranes")
def list_deliveries(
    p: DView,
    params: Params,
    status: DelStatus | None = None,
    customer_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    uninvoiced_only: bool = False,
) -> Page[DeliveryListItem]:
    stmt = del_svc.list_stmt(
        params,
        status=status,
        customer_id=customer_id,
        order_id=order_id,
        warehouse_id=warehouse_id,
        date_from=date_from,
        date_to=date_to,
        uninvoiced_only=uninvoiced_only,
    )
    rows, total = paginate(p.db, stmt, params, scalars=False)
    return Page(items=del_svc.list_items(p.db, rows), total=total, page=params.page, page_size=params.page_size)


@router.get("/deliveries/export", response_class=StreamingResponse, summary="Exportar albaranes (CSV)")
def export_deliveries(
    p: DExport,
    params: Params,
    status: DelStatus | None = None,
    customer_id: uuid.UUID | None = None,
    order_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    uninvoiced_only: bool = False,
) -> StreamingResponse:
    stmt = del_svc.list_stmt(
        params,
        status=status,
        customer_id=customer_id,
        order_id=order_id,
        warehouse_id=warehouse_id,
        date_from=date_from,
        date_to=date_to,
        uninvoiced_only=uninvoiced_only,
    )
    cols: list[tuple[str, Any]] = [
        ("numero", lambda r: r.SalesDelivery.number),
        ("fecha", lambda r: r.SalesDelivery.delivery_date),
        ("pedido", lambda r: r.onumber),
        ("cliente", lambda r: r.pname),
        ("estado", lambda r: r.SalesDelivery.status),
    ]
    return csv_response(p.db, stmt, cols, "albaranes.csv", scalars=False)


@router.post("/deliveries", response_model=DeliveryOut, status_code=201, summary="Crear albaran (borrador)")
def create_delivery(body: DeliveryIn, p: DCreate) -> DeliveryOut:
    return del_svc.create_delivery(p, body)


@router.get("/deliveries/{delivery_id}", response_model=DeliveryOut, summary="Detalle de albaran")
def get_delivery(delivery_id: uuid.UUID, p: DView) -> DeliveryOut:
    return del_svc.get_delivery(p, delivery_id)


@router.patch("/deliveries/{delivery_id}", response_model=DeliveryOut, summary="Modificar albaran en borrador")
def update_delivery(delivery_id: uuid.UUID, body: DeliveryPatch, p: DEdit) -> DeliveryOut:
    return del_svc.update_delivery(p, delivery_id, body)


@router.post("/deliveries/{delivery_id}/validate", response_model=DeliveryOut, summary="Validar albaran (sale stock)")
def validate_delivery(delivery_id: uuid.UUID, body: VersionIn, p: DApprove) -> DeliveryOut:
    return del_svc.validate_delivery(p, delivery_id, body.version)


@router.post("/deliveries/{delivery_id}/cancel", response_model=DeliveryOut, summary="Anular albaran en borrador")
def cancel_delivery(delivery_id: uuid.UUID, body: VersionIn, p: DCancel) -> DeliveryOut:
    return del_svc.cancel_delivery(p, delivery_id, body.version)


@router.get("/deliveries/{delivery_id}/pdf", response_class=Response, responses=PDF_RESPONSE, summary="PDF del albaran")
def delivery_pdf(delivery_id: uuid.UUID, p: DView, prices: bool = False) -> Response:
    d = del_svc.get_delivery(p, delivery_id)
    order = ord_svc.get_order(p.db, d.order.id)
    return _pdf(pdf.delivery_pdf(p.db, d, order, prices), f"albaran-{d.number}.pdf")


# ------------------------------------------------------------------------------ facturas
InvStatus = Literal["draft", "confirmed"]
PayStatus = Literal["pending", "partial", "paid", "overdue"]
InvType = Literal["invoice", "credit_note"]


@router.get("/invoices", response_model=Page[InvoiceListItem], summary="Listar facturas y rectificativas")
def sales_list_invoices(
    p: IView,
    params: Params,
    type: InvType | None = None,
    status: InvStatus | None = None,
    payment_status: PayStatus | None = None,
    customer_id: uuid.UUID | None = None,
    salesperson_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    total_from: Decimal | None = None,
    total_to: Decimal | None = None,
    series_id: uuid.UUID | None = None,
) -> Page[InvoiceListItem]:
    stmt = inv_svc.list_stmt(
        p.db,
        params,
        type_=type,
        status=status,
        payment_status=payment_status,
        customer_id=customer_id,
        salesperson_id=salesperson_id,
        date_from=date_from,
        date_to=date_to,
        due_from=due_from,
        due_to=due_to,
        total_from=total_from,
        total_to=total_to,
        series_id=series_id,
    )
    rows, total = paginate(p.db, stmt, params, scalars=False)
    return Page(items=inv_svc.list_items(p.db, rows), total=total, page=params.page, page_size=params.page_size)


@router.get("/invoices/export", response_class=StreamingResponse, summary="Exportar facturas (CSV)")
def sales_export_invoices(
    p: IExport,
    params: Params,
    type: InvType | None = None,
    status: InvStatus | None = None,
    payment_status: PayStatus | None = None,
    customer_id: uuid.UUID | None = None,
    salesperson_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    total_from: Decimal | None = None,
    total_to: Decimal | None = None,
    series_id: uuid.UUID | None = None,
) -> StreamingResponse:
    stmt = inv_svc.list_stmt(
        p.db,
        params,
        type_=type,
        status=status,
        payment_status=payment_status,
        customer_id=customer_id,
        salesperson_id=salesperson_id,
        date_from=date_from,
        date_to=date_to,
        due_from=due_from,
        due_to=due_to,
        total_from=total_from,
        total_to=total_to,
        series_id=series_id,
    )
    cols: list[tuple[str, Any]] = [
        ("numero", lambda r: r.SalesInvoice.number),
        ("tipo", lambda r: r.SalesInvoice.invoice_type),
        ("fecha", lambda r: r.SalesInvoice.invoice_date),
        ("vencimiento", lambda r: r.SalesInvoice.due_date),
        ("cliente", lambda r: r.pname),
        ("estado", lambda r: r.SalesInvoice.status),
        ("total", lambda r: r.SalesInvoice.amount_total),
        ("pendiente", lambda r: r.SalesInvoice.amount_residual),
    ]
    return csv_response(p.db, stmt, cols, "facturas.csv", scalars=False)


@router.post("/invoices", response_model=InvoiceOut, status_code=201, summary="Crear factura directa (borrador)")
def sales_create_invoice(body: InvoiceIn, p: ICreate) -> InvoiceOut:
    return inv_svc.create_invoice(p, body)


@router.post(
    "/invoices/generate",
    response_model=list[InvoiceOut],
    status_code=201,
    summary="Generar facturas desde pedidos o albaranes",
)
def generate_invoices(body: InvoiceGenerateIn, p: ICreate) -> list[InvoiceOut]:
    return inv_svc.generate_invoices(p, body)


@router.get("/invoices/{invoice_id}", response_model=InvoiceOut, summary="Detalle de factura")
def sales_get_invoice(invoice_id: uuid.UUID, p: IView) -> InvoiceOut:
    return inv_svc.get_invoice(p.db, invoice_id)


@router.patch("/invoices/{invoice_id}", response_model=InvoiceOut, summary="Modificar factura en borrador")
def sales_update_invoice(invoice_id: uuid.UUID, body: InvoicePatch, p: IEdit) -> InvoiceOut:
    return inv_svc.update_invoice(p, invoice_id, body)


@router.delete("/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Borrar factura en borrador")
def sales_delete_invoice(invoice_id: uuid.UUID, p: IEdit) -> Response:
    inv_svc.delete_invoice(p, invoice_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/invoices/{invoice_id}/confirm", response_model=InvoiceOut, summary="Confirmar factura (numera, inmutable)"
)
def sales_confirm_invoice(invoice_id: uuid.UUID, body: ConfirmInvoiceIn, p: IApprove) -> InvoiceOut:
    return inv_svc.confirm_invoice(p, invoice_id, body.version, body.series_id)


@router.post(
    "/invoices/{invoice_id}/credit-note",
    response_model=InvoiceOut,
    status_code=201,
    summary="Crear rectificativa (borrador)",
)
def create_credit_note(invoice_id: uuid.UUID, body: CreditNoteIn, p: ICreate) -> InvoiceOut:
    return inv_svc.create_credit_note(p, invoice_id, body)


@router.get("/invoices/{invoice_id}/payments", response_model=list[InvoicePayment], summary="Cobros de la factura")
def invoice_payments(invoice_id: uuid.UUID, p: IView) -> list[InvoicePayment]:
    return inv_svc.invoice_payments(p.db, invoice_id)


@router.get("/invoices/{invoice_id}/pdf", response_class=Response, responses=PDF_RESPONSE, summary="PDF de la factura")
def invoice_pdf(invoice_id: uuid.UUID, p: IView) -> Response:
    i = inv_svc.get_invoice(p.db, invoice_id)
    return _pdf(pdf.invoice_pdf(p.db, i), f"factura-{i.number or 'borrador'}.pdf")
