"""Tesoreria minima (docs/03-api.md §6): pagos a proveedor y partidas abiertas."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from erp.modules.treasury import service as svc
from erp.modules.treasury.schemas import OpenItem, PaymentCancelIn, PaymentIn, PaymentListItem, PaymentOut
from erp.shared.csv_export import csv_response
from erp.shared.pagination import ListParams, Page, list_params, paginate
from erp.shared.security import Principal, require

router = APIRouter(prefix="/treasury", tags=["treasury"])
Params = Annotated[ListParams, Depends(list_params)]
View = Annotated[Principal, Depends(require("treasury.payment.view"))]
Create = Annotated[Principal, Depends(require("treasury.payment.create"))]
Cancel = Annotated[Principal, Depends(require("treasury.payment.cancel"))]
Export = Annotated[Principal, Depends(require("treasury.payment.export"))]
Direction = Literal["inbound", "outbound"]


@router.get("/payments", response_model=Page[PaymentListItem], summary="Listar pagos y cobros")
def list_payments(
    p: View,
    params: Params,
    direction: Direction | None = None,
    partner_id: uuid.UUID | None = None,
    status: Literal["posted", "cancelled"] | None = None,
    method_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    amount_from: Decimal | None = None,
    amount_to: Decimal | None = None,
) -> Page[PaymentListItem]:
    stmt = svc.list_stmt(
        params,
        direction=direction,
        partner_id=partner_id,
        status=status,
        method_id=method_id,
        date_from=date_from,
        date_to=date_to,
        amount_from=amount_from,
        amount_to=amount_to,
    )
    rows, total = paginate(p.db, stmt, params, scalars=False)
    return Page(items=svc.list_items(rows), total=total, page=params.page, page_size=params.page_size)


@router.get("/payments/export", response_class=StreamingResponse, summary="Exportar pagos (CSV)")
def export_payments(
    p: Export,
    params: Params,
    direction: Direction | None = None,
    partner_id: uuid.UUID | None = None,
    status: Literal["posted", "cancelled"] | None = None,
    method_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    amount_from: Decimal | None = None,
    amount_to: Decimal | None = None,
) -> StreamingResponse:
    stmt = svc.list_stmt(
        params,
        direction=direction,
        partner_id=partner_id,
        status=status,
        method_id=method_id,
        date_from=date_from,
        date_to=date_to,
        amount_from=amount_from,
        amount_to=amount_to,
    )
    cols = [
        ("numero", lambda r: r.Payment.number),
        ("direccion", lambda r: r.Payment.direction),
        ("fecha", lambda r: r.Payment.payment_date),
        ("tercero", lambda r: r.pname),
        ("importe", lambda r: r.Payment.amount),
        ("metodo", lambda r: r.mname),
        ("referencia", lambda r: r.Payment.reference),
        ("estado", lambda r: r.Payment.status),
    ]
    return csv_response(p.db, stmt, cols, "pagos.csv", scalars=False)


@router.post("/payments", response_model=PaymentOut, status_code=201, summary="Registrar pago")
def create_payment(body: PaymentIn, p: Create) -> PaymentOut:
    return svc.create_payment(p, body)


@router.get("/payments/{payment_id}", response_model=PaymentOut, summary="Detalle de pago")
def get_payment(payment_id: uuid.UUID, p: View) -> PaymentOut:
    return svc.get_payment(p.db, payment_id)


@router.post("/payments/{payment_id}/cancel", response_model=PaymentOut, summary="Anular pago")
def cancel_payment(payment_id: uuid.UUID, body: PaymentCancelIn, p: Cancel) -> PaymentOut:
    return svc.cancel_payment(p, payment_id, body.version, body.reason)


@router.get("/open-items", response_model=list[OpenItem], summary="Partidas abiertas de un tercero")
def open_items(p: View, direction: Direction, partner_id: Annotated[uuid.UUID, Query()]) -> list[OpenItem]:
    return svc.open_items(p.db, direction, partner_id)
