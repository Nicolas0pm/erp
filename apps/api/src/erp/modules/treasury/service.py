"""Pagos a proveedor (RF-COM-011, ADR-019): contabilizados al crear, anulables; actualizan el pendiente de la factura.

F1: solo `outbound` (pagos a facturas de proveedor). Los cobros (`inbound`) se activan con ventas (RC-21): la tabla
ya tiene `sales_invoice_id` pero sin FK hasta la migracion de ventas.

Idempotencia: cada asignacion se limita al pendiente de la factura (bloqueada FOR UPDATE), de modo que repetir la misma
peticion falla con `409 AMOUNT_EXCEEDS_RESIDUAL` en vez de pagar dos veces.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.masterdata.models import Partner, PaymentMethod
from erp.modules.purchasing import related as rel
from erp.modules.purchasing.common import new_number, stamps
from erp.modules.purchasing.models import SupplierInvoice
from erp.modules.sales import related as srel
from erp.modules.sales.models import SalesInvoice
from erp.modules.treasury.models import Payment, PaymentAllocation
from erp.modules.treasury.schemas import (
    AllocationOut,
    MethodRef,
    OpenItem,
    PaymentIn,
    PaymentListItem,
    PaymentOut,
)
from erp.shared.clock import utcnow
from erp.shared.commercial import PartnerRef, RelatedDocRef, doc_context, today
from erp.shared.dbutil import check_version, flush_checked
from erp.shared.docutil import apply_to_installments, refresh_payment_status, restore_installments
from erp.shared.errors import AppError, FieldError, conflict, forbidden, not_found, unprocessable
from erp.shared.events import emit
from erp.shared.ids import uuid7
from erp.shared.pagination import ListParams, apply_sort, ilike_any
from erp.shared.security import Principal

ZERO = Decimal(0)
SORTABLE = {
    "number": Payment.number,
    "date": Payment.payment_date,
    "amount": Payment.amount,
    "status": Payment.status,
    "created_at": Payment.created_at,
}


def _err(status: int, code: str, field: str, detail: str) -> AppError:
    return AppError(status, code, detail, errors=[FieldError(field=field, code=code)])


# ------------------------------------------------------------------------------ salida
def load_payment(db: Session, pid: uuid.UUID) -> Payment:
    p = db.execute(
        select(Payment)
        .where(Payment.id == pid)
        .options(selectinload(Payment.allocations))
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if p is None:
        raise not_found("Pago")
    return p


def payment_out(db: Session, pay: Payment) -> PaymentOut:
    partner = db.get(Partner, pay.partner_id)
    method = db.get(PaymentMethod, pay.payment_method_id)
    assert partner is not None and method is not None
    sup_ids = [a.supplier_invoice_id for a in pay.allocations if a.supplier_invoice_id]
    sal_ids = [a.sales_invoice_id for a in pay.allocations if a.sales_invoice_id]
    invs = {i.id: i for i in db.execute(select(SupplierInvoice).where(SupplierInvoice.id.in_(sup_ids))).scalars()}
    sinvs = {i.id: i for i in db.execute(select(SalesInvoice).where(SalesInvoice.id.in_(sal_ids))).scalars()}
    origin, targets = rel.related_of(db, "payment", pay.id)
    o2, t2 = srel.related_of(db, "payment", pay.id)
    origin, targets = origin + o2, targets + t2
    return PaymentOut(
        id=pay.id,
        number=pay.number,
        direction=pay.direction,
        status=pay.status,
        date=pay.payment_date,
        partner=PartnerRef(id=partner.id, code=partner.code, name=partner.name),
        amount=pay.amount,
        currency_code=pay.currency_code,
        payment_method=MethodRef(id=method.id, name=method.name),
        reference=pay.reference,
        notes=pay.notes,
        allocations=[
            AllocationOut(
                document=rel.invoice_ref(invs[a.supplier_invoice_id])
                if a.supplier_invoice_id
                else srel.invoice_ref(sinvs[a.sales_invoice_id]),  # type: ignore[index]
                amount=a.amount,
            )
            for a in pay.allocations
        ],
        cancel_reason=pay.cancel_reason,
        related=origin + targets,
        version=pay.version,
        **stamps(db, pay),
    )


def get_payment(db: Session, pid: uuid.UUID) -> PaymentOut:
    return payment_out(db, load_payment(db, pid))


# ------------------------------------------------------------------------------ vencimientos
def _lock_invoices(db: Session, model: Any, ids: list[uuid.UUID]) -> dict[uuid.UUID, Any]:
    rows = db.execute(
        select(model)
        .where(model.id.in_(ids))
        .options(selectinload(model.installments))
        .order_by(model.id)
        .with_for_update(of=model)
        .execution_options(populate_existing=True)
    ).scalars()
    return {i.id: i for i in rows}


def _alloc_doc(a: PaymentAllocation) -> uuid.UUID:
    doc = a.supplier_invoice_id or a.sales_invoice_id
    assert doc is not None
    return doc


def _payment_payload(db: Session, pay: Payment, invs: dict[uuid.UUID, Any]) -> dict[str, Any]:
    partner = db.get(Partner, pay.partner_id)
    method = db.get(PaymentMethod, pay.payment_method_id)
    assert partner is not None and method is not None
    kind = "supplier_invoice" if pay.direction == "outbound" else "sales_invoice"
    return {
        "payment_id": pay.id,
        "number": pay.number,
        "direction": pay.direction,
        "date": pay.payment_date,
        "currency_code": pay.currency_code,
        "exchange_rate": pay.exchange_rate,
        "amount": pay.amount,
        "amount_base": pay.amount * pay.exchange_rate,
        "reference": pay.reference,
        "partner": {"id": partner.id, "code": partner.code, "name": partner.name, "tax_id": partner.tax_id},
        "payment_method": {"id": method.id, "name": method.name, "kind": method.kind},
        "allocations": [
            {
                "document_type": kind,
                "document_id": _alloc_doc(a),
                "number": invs[_alloc_doc(a)].number,
                "supplier_invoice_number": getattr(invs[_alloc_doc(a)], "supplier_invoice_number", None),
                "amount": a.amount,
            }
            for a in pay.allocations
        ],
    }


# ------------------------------------------------------------------------------ operaciones
def create_payment(p: Principal, data: PaymentIn) -> PaymentOut:
    db = p.db
    outbound = data.direction == "outbound"
    perm = "treasury.payment.create_outbound" if outbound else "treasury.payment.create_inbound"
    if not p.has(perm):
        raise forbidden("PERMISSION_DENIED", "No tienes permiso para registrar este tipo de movimiento")
    partner = db.get(Partner, data.partner_id)
    if partner is None or not (partner.is_supplier if outbound else partner.is_customer):
        raise unprocessable("partner_id", "INVALID_REFERENCE", "El tercero no existe o no tiene el rol adecuado")
    if db.get(PaymentMethod, data.payment_method_id) is None:
        raise unprocessable("payment_method_id", "INVALID_REFERENCE", "El metodo de pago no existe")
    doc_type = "supplier_invoice" if outbound else "sales_invoice"
    model: Any = SupplierInvoice if outbound else SalesInvoice
    if any(a.document_type != doc_type for a in data.allocations):
        raise unprocessable(
            "allocations", "DOCUMENT_TYPE_MISMATCH", "El tipo de documento no corresponde a la direccion del pago"
        )
    if sum((a.amount for a in data.allocations), ZERO) != data.amount:
        raise _err(
            422, "ALLOCATION_SUM_MISMATCH", "allocations", "La suma de las asignaciones debe ser igual al importe"
        )
    ids = [a.document_id for a in data.allocations]
    if len(set(ids)) != len(ids):
        raise _err(422, "DUPLICATE_ALLOCATION", "allocations", "Factura repetida en las asignaciones")
    ctx = doc_context(db)
    invs = _lock_invoices(db, model, ids)
    for n, a in enumerate(data.allocations):
        inv = invs.get(a.document_id)
        if inv is None:
            raise _err(422, "INVALID_REFERENCE", f"allocations[{n}].document_id", "La factura no existe")
        if inv.status != "confirmed":
            raise conflict("INVOICE_NOT_CONFIRMED", "La factura no esta confirmada")
        if not outbound and inv.invoice_type != "invoice":
            raise _err(
                422,
                "CREDIT_NOTE_NOT_PAYABLE",
                f"allocations[{n}].document_id",
                "Una rectificativa no se cobra: se aplica a su factura",
            )
        if inv.partner_id != partner.id:
            raise _err(422, "PARTNER_MISMATCH", f"allocations[{n}].document_id", "La factura es de otro tercero")
        if (data.currency_code or inv.currency_code) != inv.currency_code or inv.currency_code != ctx.base_currency:
            raise _err(422, "CURRENCY_MISMATCH", "currency_code", "La moneda no coincide con la de la factura")
        if a.amount > inv.amount_residual:
            raise conflict("AMOUNT_EXCEEDS_RESIDUAL", "El importe supera el pendiente de la factura")
    d = data.date or today(db)
    num = new_number(db, "payment_out" if outbound else "payment_in", d)
    pay = Payment(
        id=uuid7(),
        company_id=p.active_company,
        series_id=num.series_id,
        fiscal_year_id=num.fiscal_year_id,
        number_seq=num.number_seq,
        number=num.number,
        direction=data.direction,
        partner_id=partner.id,
        payment_date=d,
        amount=data.amount,
        currency_code=ctx.base_currency,
        exchange_rate=Decimal(1),
        payment_method_id=data.payment_method_id,
        reference=data.reference,
        notes=data.notes,
        status="posted",
    )
    pay.allocations = [
        PaymentAllocation(
            id=uuid7(),
            company_id=pay.company_id,
            direction=data.direction,
            partner_id=partner.id,
            supplier_invoice_id=a.document_id if outbound else None,
            sales_invoice_id=None if outbound else a.document_id,
            amount=a.amount,
            created_by=p.user.id,
        )
        for a in data.allocations
    ]
    db.add(pay)
    flush_checked(db)
    for a in data.allocations:
        inv = invs[a.document_id]
        inv.amount_residual -= a.amount
        apply_to_installments(inv, a.amount)
        refresh_payment_status(inv)
    flush_checked(db)
    emit(db, "PaymentPosted", "payment", pay.id, _payment_payload(db, pay, invs))
    return payment_out(db, load_payment(db, pay.id))


def cancel_payment(p: Principal, pid: uuid.UUID, version: int, reason: str) -> PaymentOut:
    db = p.db
    pay = load_payment(db, pid)
    check_version(pay, version)
    if pay.status != "posted":
        raise conflict("INVALID_STATE_TRANSITION", "El pago ya esta anulado")
    model: Any = SupplierInvoice if pay.direction == "outbound" else SalesInvoice
    invs = _lock_invoices(db, model, [_alloc_doc(a) for a in pay.allocations])
    for a in pay.allocations:
        inv = invs[_alloc_doc(a)]
        inv.amount_residual += a.amount
        restore_installments(inv, a.amount)
        refresh_payment_status(inv)
        if pay.direction == "inbound":
            from erp.modules.sales.invoices_service import apply_pending_credits

            apply_pending_credits(db, p.user.id, inv)  # R5: compensa abonos que habian quedado a favor
    pay.status = "cancelled"
    pay.cancelled_at = utcnow()
    pay.cancelled_by = p.user.id
    pay.cancel_reason = reason
    flush_checked(db)
    payload = _payment_payload(db, pay, invs)
    payload.update({"reason": reason, "cancelled_at": pay.cancelled_at})
    emit(db, "PaymentCancelled", "payment", pay.id, payload)
    return payment_out(db, load_payment(db, pay.id))


# ------------------------------------------------------------------------------ listados
def list_stmt(
    params: ListParams,
    *,
    direction: str | None,
    partner_id: uuid.UUID | None,
    status: str | None,
    method_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    amount_from: Decimal | None,
    amount_to: Decimal | None,
) -> Select[Any]:
    stmt = (
        select(Payment, Partner.code.label("pcode"), Partner.name.label("pname"), PaymentMethod.name.label("mname"))
        .join(Partner, Partner.id == Payment.partner_id)
        .join(PaymentMethod, PaymentMethod.id == Payment.payment_method_id)
    )
    if direction:
        stmt = stmt.where(Payment.direction == direction)
    if partner_id:
        stmt = stmt.where(Payment.partner_id == partner_id)
    if status:
        stmt = stmt.where(Payment.status == status)
    if method_id:
        stmt = stmt.where(Payment.payment_method_id == method_id)
    for col, lo, hi in ((Payment.payment_date, date_from, date_to), (Payment.amount, amount_from, amount_to)):
        if lo is not None:
            stmt = stmt.where(col >= lo)
        if hi is not None:
            stmt = stmt.where(col <= hi)
    if params.q:
        stmt = stmt.where(ilike_any(params.q, Payment.number, Payment.reference, Partner.name, Partner.code))
    return apply_sort(stmt, params, SORTABLE, ["-date", "-number"], Payment.id)


def list_items(rows: list[Any]) -> list[PaymentListItem]:
    return [
        PaymentListItem(
            id=r.Payment.id,
            number=r.Payment.number,
            direction=r.Payment.direction,
            status=r.Payment.status,
            date=r.Payment.payment_date,
            partner=PartnerRef(id=r.Payment.partner_id, code=r.pcode, name=r.pname),
            amount=r.Payment.amount,
            currency_code=r.Payment.currency_code,
            payment_method=MethodRef(id=r.Payment.payment_method_id, name=r.mname),
            reference=r.Payment.reference,
            version=r.Payment.version,
        )
        for r in rows
    ]


def open_items(db: Session, direction: str, partner_id: uuid.UUID) -> list[OpenItem]:
    """Documentos con pendiente de pago (para el formulario de pago). Cobros: vacio hasta ventas."""
    if direction == "inbound":
        return _open_sales(db, partner_id)
    invs = db.execute(
        select(SupplierInvoice)
        .where(
            SupplierInvoice.partner_id == partner_id,
            SupplierInvoice.status == "confirmed",
            SupplierInvoice.amount_residual > 0,
        )
        .options(selectinload(SupplierInvoice.installments))
        .order_by(SupplierInvoice.due_date, SupplierInvoice.number)
    ).scalars()
    out = []
    for i in invs:
        due = min((x.due_date for x in i.installments if x.amount_residual > 0), default=i.due_date or i.invoice_date)
        out.append(
            OpenItem(
                document=RelatedDocRef(
                    type="supplier_invoice", id=i.id, number=i.number, status=i.status, date=i.invoice_date
                ),
                due_date=due,
                total=i.amount_total,
                residual=i.amount_residual,
            )
        )
    return out


def _open_sales(db: Session, partner_id: uuid.UUID) -> list[OpenItem]:
    invs = db.execute(
        select(SalesInvoice)
        .where(
            SalesInvoice.partner_id == partner_id,
            SalesInvoice.status == "confirmed",
            SalesInvoice.invoice_type == "invoice",
            SalesInvoice.amount_residual > 0,
        )
        .options(selectinload(SalesInvoice.installments))
        .order_by(SalesInvoice.due_date, SalesInvoice.number)
    ).scalars()
    return [
        OpenItem(
            document=srel.invoice_ref(i),
            due_date=min(
                (x.due_date for x in i.installments if x.amount_residual > 0), default=i.due_date or i.invoice_date
            ),
            total=i.amount_total,
            residual=i.amount_residual,
        )
        for i in invs
    ]
