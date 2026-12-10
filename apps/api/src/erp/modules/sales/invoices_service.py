"""Facturas de venta y rectificativas (RF-VEN-007/008/009): borrador -> confirmada (inmutable, numerada al confirmar).

- Serie propia para rectificativas (`sales_credit_note`); regla de fecha no decreciente por serie (DATE_BEFORE_LAST_INVOICE).
- RC-23 (opcion (a)): una rectificativa confirmada se APLICA a su factura original (`credit_allocations`): baja su pendiente
  y sus vencimientos; el sobrante (si la original ya estaba cobrada) queda como saldo a favor en la rectificativa.
"""

import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.core.models import DocumentSeries, FiscalYear
from erp.modules.masterdata.models import Partner, Product, Tax
from erp.modules.sales import common as sc
from erp.modules.sales.models import (
    CreditAllocation,
    SalesDelivery,
    SalesDeliveryLine,
    SalesInvoice,
    SalesInvoiceInstallment,
    SalesInvoiceLine,
    SalesInvoiceLineTax,
    SalesInvoiceTax,
    SalesOrder,
    SalesOrderLine,
)
from erp.modules.sales.orders_service import refresh_statuses
from erp.modules.sales.related import invoice_ref, related_of
from erp.modules.sales.schemas import (
    CreditNoteIn,
    InstallmentOut,
    InvoiceGenerateIn,
    InvoiceIn,
    InvoiceLineIn,
    InvoiceLineOut,
    InvoiceListItem,
    InvoiceOut,
    InvoicePatch,
    InvoicePayment,
    SeriesRef,
)
from erp.modules.treasury.models import Payment, PaymentAllocation
from erp.shared.clock import utcnow
from erp.shared.commercial import (
    PartnerRef,
    TaxBreakdownOut,
    build_installments,
    check_address,
    check_currency,
    check_payment_refs,
    default_billing_address,
    doc_context,
    partner_snapshot,
    resolve_lines,
    today,
    totals_from_rows,
)
from erp.shared.dbutil import check_version, flush_checked, user_refs
from erp.shared.docutil import apply_to_installments, new_number, refresh_payment_status
from erp.shared.errors import AppError, FieldError, conflict, not_found
from erp.shared.events import emit
from erp.shared.ids import uuid7
from erp.shared.pagination import ListParams, apply_sort, ilike_any
from erp.shared.security import Principal

ZERO = Decimal(0)
SORTABLE = {
    "number": SalesInvoice.number,
    "date": SalesInvoice.invoice_date,
    "due_date": SalesInvoice.due_date,
    "total": SalesInvoice.amount_total,
    "status": SalesInvoice.status,
    "created_at": SalesInvoice.created_at,
}
SERIES_TYPE = {"invoice": "sales_invoice", "credit_note": "sales_credit_note"}


def _err(status: int, code: str, field: str, detail: str) -> AppError:
    return AppError(status, code, detail, errors=[FieldError(field=field, code=code)])


# ------------------------------------------------------------------------------ carga y salida
def load_invoice(db: Session, iid: uuid.UUID, *, lock: bool = False) -> SalesInvoice:
    q = (
        select(SalesInvoice)
        .where(SalesInvoice.id == iid)
        .options(
            selectinload(SalesInvoice.lines).selectinload(SalesInvoiceLine.taxes),
            selectinload(SalesInvoice.taxes),
            selectinload(SalesInvoice.installments),
        )
        .execution_options(populate_existing=True)
    )
    if lock:
        q = q.with_for_update(of=SalesInvoice)
    i = db.execute(q).scalar_one_or_none()
    if i is None:
        raise not_found("Factura")
    return i


def effective_payment_status(db: Session, i: SalesInvoice) -> str:
    if i.status == "confirmed" and i.invoice_type == "invoice" and i.amount_residual > 0:
        t = today(db)
        if any(x.due_date < t and x.amount_residual > 0 for x in i.installments):
            return "overdue"
    return i.payment_status


def invoice_out(db: Session, i: SalesInvoice) -> InvoiceOut:
    outs, _t = sc.line_outs(db, i)
    origin, targets = related_of(db, "sales_credit_note" if i.invoice_type == "credit_note" else "sales_invoice", i.id)
    header = sc.header_fields(
        db, i, number=i.number, date_=i.invoice_date, related=origin + targets, partner_raw=i.partner_snapshot
    )
    if i.taxes:  # confirmada: manda el desglose guardado
        header["totals"].tax_breakdown = [
            TaxBreakdownOut(tax_id=x.tax_id, name=x.tax_name, rate=x.tax_rate, base=x.base_amount, amount=x.tax_amount)
            for x in sorted(i.taxes, key=lambda x: x.tax_name)
        ]
    series = db.get(DocumentSeries, i.series_id) if i.series_id else None
    fy = db.get(FiscalYear, i.fiscal_year_id) if i.fiscal_year_id else None
    rect = db.get(SalesInvoice, i.rectified_invoice_id) if i.rectified_invoice_id else None
    col = CreditAllocation.invoice_id if i.invoice_type == "invoice" else CreditAllocation.credit_note_id
    credited = db.execute(select(func.coalesce(func.sum(CreditAllocation.amount), 0)).where(col == i.id)).scalar_one()
    confirmed = i.status == "confirmed"
    paid = ZERO
    if confirmed and i.invoice_type == "invoice":
        paid = i.amount_total - i.amount_residual - Decimal(credited)
    return InvoiceOut(
        **header,
        type=i.invoice_type,
        series=SeriesRef(id=series.id, code=series.code) if series else None,
        fiscal_year_code=fy.code if fy else None,
        rectified_invoice=invoice_ref(rect) if rect else None,
        credit_reason=i.rectification_reason,
        confirmed_at=i.confirmed_at,
        due_date=i.due_date,
        installments=[
            InstallmentOut(due_date=x.due_date, amount=x.amount, amount_paid=x.amount - x.amount_residual)
            for x in i.installments
        ],
        amount_paid=paid,
        amount_credited=Decimal(credited),
        amount_residual=i.amount_residual,
        payment_status=effective_payment_status(db, i),
        salesperson=sc.user_ref_of(db, i.salesperson_id),
        lines=[
            InvoiceLineOut(
                **f,
                order_line_id=ln.order_line_id,
                delivery_line_id=ln.delivery_line_id,
                rectified_line_id=ln.rectified_line_id,
            )
            for ln, f in outs
        ],
    )


def get_invoice(db: Session, iid: uuid.UUID) -> InvoiceOut:
    return invoice_out(db, load_invoice(db, iid))


# ------------------------------------------------------------------------------ validaciones y lineas
def _check_series(db: Session, series_id: uuid.UUID | None, kind: str) -> None:
    if series_id is None:
        return
    s = db.get(DocumentSeries, series_id)
    if s is None or s.document_type != SERIES_TYPE[kind] or not s.is_active:
        raise _err(
            422,
            "INVALID_REFERENCE",
            "series_id",
            "La serie no existe, no esta activa o no es de este tipo de documento",
        )


def _check_links(db: Session, partner_id: uuid.UUID, lines: list[InvoiceLineIn]) -> None:
    ol_ids = {ln.order_line_id for ln in lines if ln.order_line_id}
    dl_ids = {ln.delivery_line_id for ln in lines if ln.delivery_line_id}
    orders: dict[uuid.UUID, SalesOrder] = {}
    if ol_ids:
        for ol, o in db.execute(
            select(SalesOrderLine, SalesOrder)
            .join(SalesOrder, SalesOrder.id == SalesOrderLine.order_id)
            .where(SalesOrderLine.id.in_(ol_ids))
        ).all():
            orders[ol.id] = o
    dels: dict[uuid.UUID, tuple[SalesDeliveryLine, SalesDelivery]] = {}
    if dl_ids:
        for dl, d in db.execute(
            select(SalesDeliveryLine, SalesDelivery)
            .join(SalesDelivery, SalesDelivery.id == SalesDeliveryLine.delivery_id)
            .where(SalesDeliveryLine.id.in_(dl_ids))
        ).all():
            dels[dl.id] = (dl, d)
    for i, ln in enumerate(lines):
        if ln.delivery_line_id:
            hit = dels.get(ln.delivery_line_id)
            if hit is None or hit[1].partner_id != partner_id or hit[1].status != "validated":
                raise _err(422, "INVALID_REFERENCE", f"lines[{i}].delivery_line_id", "La linea de albaran no es valida")
            if ln.order_line_id and ln.order_line_id != hit[0].order_line_id:
                raise _err(
                    422, "INVALID_REFERENCE", f"lines[{i}].order_line_id", "No coincide con la linea del albaran"
                )
            ln.order_line_id = hit[0].order_line_id
            if ln.order_line_id not in orders:
                ol_o = db.execute(
                    select(SalesOrder)
                    .join(SalesOrderLine, SalesOrderLine.order_id == SalesOrder.id)
                    .where(SalesOrderLine.id == ln.order_line_id)
                ).scalar_one()
                orders[ln.order_line_id] = ol_o
        if ln.order_line_id:
            ord_ = orders.get(ln.order_line_id)
            if ord_ is None or ord_.partner_id != partner_id or ord_.status not in ("confirmed", "closed"):
                raise _err(422, "INVALID_REFERENCE", f"lines[{i}].order_line_id", "La linea de pedido no es facturable")


def _check_credit_terms(
    db: Session, credit: SalesInvoice, resolved: list[Any], rect_lines: list[uuid.UUID | None] | None
) -> list[uuid.UUID | None]:
    """R1: una rectificativa no puede abonar mas de lo facturado ni cambiar las condiciones de la linea original.

    Producto, unidad, descuento e impuestos deben coincidir con la linea rectificada y el precio unitario no puede
    superarlo. Cada linea debe seguir apuntando a una linea de la original.
    """
    if rect_lines is None:  # edicion de un borrador: el origen es el de la linea existente
        known = {ln.id: ln.rectified_line_id for ln in credit.lines}
        rect_lines = []
        for n, r in enumerate(resolved):
            origin = known.get(r.id) if r.id is not None else None
            if origin is None:
                raise _err(
                    422,
                    "CREDIT_LINE_WITHOUT_ORIGIN",
                    f"lines[{n}]",
                    "Una rectificativa solo admite las lineas de la factura original (indica el id de la linea)",
                )
            rect_lines.append(origin)
    orig = {
        x.id: x
        for x in db.execute(
            select(SalesInvoiceLine)
            .where(SalesInvoiceLine.id.in_([x for x in rect_lines if x]))
            .options(selectinload(SalesInvoiceLine.taxes))
        ).scalars()
    }
    for n, (r, oid) in enumerate(zip(resolved, rect_lines, strict=True)):
        o = orig.get(oid) if oid else None
        if o is None:
            raise _err(422, "CREDIT_LINE_WITHOUT_ORIGIN", f"lines[{n}]", "La linea no tiene linea de origen")
        pid = r.product.id if r.product else None
        if pid != o.product_id:
            raise _err(422, "CREDIT_TERMS_CHANGED", f"lines[{n}].product_id", "El producto no puede cambiar")
        if r.uom.id != o.uom_id:
            raise _err(422, "CREDIT_TERMS_CHANGED", f"lines[{n}].uom_id", "La unidad no puede cambiar")
        if r.discount_pct != o.discount_pct:
            raise _err(422, "CREDIT_TERMS_CHANGED", f"lines[{n}].discount_percent", "El descuento no puede cambiar")
        if {t.id for t in r.taxes} != {t.tax_id for t in o.taxes}:
            raise _err(422, "CREDIT_TERMS_CHANGED", f"lines[{n}].tax_ids", "Los impuestos no pueden cambiar")
        if r.unit_price > o.unit_price:
            raise _err(
                422, "CREDIT_EXCEEDS_INVOICED", f"lines[{n}].unit_price", "El precio supera el de la factura original"
            )
    return rect_lines


def _check_credit_date(credit: SalesInvoice, orig: SalesInvoice) -> None:
    if credit.invoice_date < orig.invoice_date:
        raise _err(
            422,
            "CREDIT_DATE_BEFORE_ORIGINAL",
            "date",
            "La fecha de la rectificativa no puede ser anterior a la de la factura original",
        )


def _set_lines(
    db: Session, inv_: SalesInvoice, lines_in: list[InvoiceLineIn], rect_lines: list[uuid.UUID | None] | None = None
) -> None:
    resolved = resolve_lines(db, lines_in, scope="sale")
    _check_links(db, inv_.partner_id, lines_in)
    if inv_.invoice_type == "credit_note":
        rect_lines = _check_credit_terms(db, inv_, resolved, rect_lines)

    def extras(idx: int) -> dict[str, Any]:
        ln = lines_in[idx - 1]
        out: dict[str, Any] = {"order_line_id": ln.order_line_id, "delivery_line_id": ln.delivery_line_id}
        if rect_lines is not None:
            out["rectified_line_id"] = rect_lines[idx - 1]
        return out

    sc.set_lines(
        db,
        inv_,
        resolved,
        line_cls=SalesInvoiceLine,
        tax_cls=SalesInvoiceLineTax,
        parent_fk="invoice_id",
        extras=extras,
        tax_extras={"invoice_id": inv_.id},
    )


def _installment_override(inv_: SalesInvoice, d: date | None) -> None:
    if d is not None and d < inv_.invoice_date:
        raise _err(422, "INVALID_DUE_DATE", "due_date_override", "El vencimiento es anterior a la fecha de la factura")
    inv_.due_date = d


# ------------------------------------------------------------------------------ crear y editar
def create_invoice(
    p: Principal,
    data: InvoiceIn,
    *,
    kind: str = "invoice",
    rectified: SalesInvoice | None = None,
    reason: str | None = None,
    rect_lines: list[uuid.UUID | None] | None = None,
) -> InvoiceOut:
    db = p.db
    check_currency(db, data.currency_code)
    partner = sc.load_customer(db, data.partner_id)
    d = data.date or today(db)
    term = data.payment_term_id or partner.customer_payment_term_id
    method = data.payment_method_id or partner.customer_payment_method_id
    check_payment_refs(db, term, method)
    check_address(db, partner.id, data.invoice_address_id, "invoice_address_id")
    check_address(db, partner.id, data.delivery_address_id, "delivery_address_id")
    pit = data.prices_include_tax if data.prices_include_tax is not None else doc_context(db).default_prices_include_tax
    i = SalesInvoice(
        id=uuid7(),
        company_id=p.active_company,
        invoice_type=kind,
        partner_id=partner.id,
        invoice_date=d,
        status="draft",
        payment_status="pending",
        amount_residual=ZERO,
        rectified_invoice_id=rectified.id if rectified else None,
        rectification_reason=reason,
        currency_code=doc_context(db).base_currency,
        exchange_rate=Decimal(1),
        prices_include_tax=pit,
        payment_term_id=term,
        payment_method_id=method,
        billing_address_id=data.invoice_address_id or default_billing_address(db, partner.id),
        delivery_address_id=data.delivery_address_id,
        notes=data.notes,
        internal_notes=data.internal_notes,
        salesperson_id=sc.pick_salesperson(db, data.salesperson_id, partner, p.user.id),
    )
    i.lines, i.taxes, i.installments = [], [], []
    db.add(i)
    flush_checked(db)
    _set_lines(db, i, data.lines, rect_lines)
    _installment_override(i, data.due_date_override)
    flush_checked(db)
    return invoice_out(db, load_invoice(db, i.id))


def _require_draft(i: SalesInvoice) -> None:
    if i.status != "draft":
        raise conflict("INVOICE_IMMUTABLE", "La factura esta confirmada: no se puede modificar")


def update_invoice(p: Principal, iid: uuid.UUID, data: InvoicePatch) -> InvoiceOut:
    db = p.db
    i = load_invoice(db, iid)
    check_version(i, data.version)
    _require_draft(i)
    sent = data.model_fields_set
    if "currency_code" in sent:
        check_currency(db, data.currency_code)
    partner = db.get(Partner, i.partner_id)
    assert partner is not None
    if data.partner_id is not None and data.partner_id != i.partner_id:
        if i.rectified_invoice_id:
            raise conflict("RECTIFIED_PARTNER", "El cliente de una rectificativa no se cambia")
        partner = sc.load_customer(db, data.partner_id)
        i.partner_id = partner.id
        i.billing_address_id = default_billing_address(db, partner.id)
        i.delivery_address_id = None
    if data.date is not None:
        i.invoice_date = data.date
        if i.invoice_type == "credit_note" and i.rectified_invoice_id:
            _check_credit_date(i, load_invoice(db, i.rectified_invoice_id))
    if (
        i.invoice_type == "credit_note"
        and data.prices_include_tax is not None
        and data.prices_include_tax != i.prices_include_tax
    ):
        raise _err(422, "CREDIT_TERMS_CHANGED", "prices_include_tax", "Una rectificativa hereda el modo de precios")
    if "payment_term_id" in sent or "payment_method_id" in sent:
        term = data.payment_term_id if "payment_term_id" in sent else i.payment_term_id
        method = data.payment_method_id if "payment_method_id" in sent else i.payment_method_id
        check_payment_refs(db, term, method)
        i.payment_term_id, i.payment_method_id = term, method
    if "invoice_address_id" in sent:
        check_address(db, partner.id, data.invoice_address_id, "invoice_address_id")
        i.billing_address_id = data.invoice_address_id
    if "delivery_address_id" in sent:
        check_address(db, partner.id, data.delivery_address_id, "delivery_address_id")
        i.delivery_address_id = data.delivery_address_id
    if "salesperson_id" in sent:
        i.salesperson_id = sc.check_salesperson(db, data.salesperson_id)
    for f in ("notes", "internal_notes"):
        if f in sent:
            setattr(i, f, getattr(data, f))
    if data.prices_include_tax is not None:
        i.prices_include_tax = data.prices_include_tax
    if data.lines is not None:
        _set_lines(db, i, data.lines)
    elif data.prices_include_tax is not None:
        t = totals_from_rows(db, i.lines, i.prices_include_tax)
        i.amount_net, i.amount_tax, i.amount_total = t.net, t.tax, t.total
    if "due_date_override" in sent:
        _installment_override(i, data.due_date_override)
    flush_checked(db)
    return invoice_out(db, load_invoice(db, i.id))


def delete_invoice(p: Principal, iid: uuid.UUID) -> None:
    i = load_invoice(p.db, iid)
    _require_draft(i)
    p.db.delete(i)
    flush_checked(p.db)


# ------------------------------------------------------------------------------ confirmar
def _check_quantities(db: Session, i: SalesInvoice) -> dict[uuid.UUID, SalesOrderLine]:
    asked_ol: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    asked_dl: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    asked_rl: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for ln in i.lines:
        if ln.order_line_id:
            asked_ol[ln.order_line_id] += ln.quantity
        if ln.delivery_line_id:
            asked_dl[ln.delivery_line_id] += ln.quantity
        if ln.rectified_line_id:
            asked_rl[ln.rectified_line_id] += ln.quantity
    locked: dict[uuid.UUID, SalesOrderLine] = {}
    if i.invoice_type == "invoice" and asked_ol:
        locked = {
            ol.id: ol
            for ol in db.execute(
                select(SalesOrderLine)
                .where(SalesOrderLine.id.in_(list(asked_ol)))
                .order_by(SalesOrderLine.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalars()
        }
        for idx, ln in enumerate(i.lines):
            if (
                ln.order_line_id
                and locked[ln.order_line_id].qty_invoiced + asked_ol[ln.order_line_id]
                > locked[ln.order_line_id].quantity
            ):
                raise _err(
                    422,
                    "QUANTITY_EXCEEDS_PENDING",
                    f"lines[{idx}].quantity",
                    "La cantidad supera lo pendiente de facturar",
                )
    if i.invoice_type == "invoice" and asked_dl:
        # R6: se bloquean las lineas de albaran (por id) ANTES de leer lo ya facturado, para serializar facturas concurrentes
        dls = {
            x.id: x
            for x in db.execute(
                select(SalesDeliveryLine)
                .where(SalesDeliveryLine.id.in_(list(asked_dl)))
                .order_by(SalesDeliveryLine.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalars()
        }
        billed = dict(
            db.execute(
                select(SalesInvoiceLine.delivery_line_id, func.sum(SalesInvoiceLine.quantity))
                .join(SalesInvoice, SalesInvoice.id == SalesInvoiceLine.invoice_id)
                .where(
                    SalesInvoiceLine.delivery_line_id.in_(list(asked_dl)),
                    SalesInvoice.status == "confirmed",
                    SalesInvoice.invoice_type == "invoice",
                    SalesInvoice.id != i.id,
                )
                .group_by(SalesInvoiceLine.delivery_line_id)
            ).all()
        )
        for idx, ln in enumerate(i.lines):
            if (
                ln.delivery_line_id
                and Decimal(billed.get(ln.delivery_line_id, 0)) + asked_dl[ln.delivery_line_id]
                > dls[ln.delivery_line_id].quantity
            ):
                raise _err(
                    422,
                    "QUANTITY_EXCEEDS_PENDING",
                    f"lines[{idx}].quantity",
                    "La cantidad supera lo albaranado pendiente de facturar",
                )
    if i.invoice_type == "credit_note":
        if any(ln.rectified_line_id is None for ln in i.lines):
            raise _err(
                422,
                "CREDIT_LINE_WITHOUT_ORIGIN",
                "lines",
                "Toda linea de una rectificativa referencia una linea de la factura original",
            )
        _check_credit_limits(db, i.id, asked_rl, i.lines)
    return locked


def _check_credit_limits(
    db: Session, credit_id: uuid.UUID | None, asked: dict[uuid.UUID, Decimal], lines: list[SalesInvoiceLine]
) -> None:
    ids = list(asked)
    if not ids:
        return
    orig = {x.id: x for x in db.execute(select(SalesInvoiceLine).where(SalesInvoiceLine.id.in_(ids))).scalars()}
    q = (
        select(SalesInvoiceLine.rectified_line_id, func.sum(SalesInvoiceLine.quantity))
        .join(SalesInvoice, SalesInvoice.id == SalesInvoiceLine.invoice_id)
        .where(SalesInvoiceLine.rectified_line_id.in_(ids), SalesInvoice.status == "confirmed")
        .group_by(SalesInvoiceLine.rectified_line_id)
    )
    if credit_id:
        q = q.where(SalesInvoice.id != credit_id)
    done = dict(db.execute(q).all())
    qn = (
        select(SalesInvoiceLine.rectified_line_id, func.sum(SalesInvoiceLine.line_net), func.count())
        .join(SalesInvoice, SalesInvoice.id == SalesInvoiceLine.invoice_id)
        .where(SalesInvoiceLine.rectified_line_id.in_(ids), SalesInvoice.status == "confirmed")
        .group_by(SalesInvoiceLine.rectified_line_id)
    )
    if credit_id:
        qn = qn.where(SalesInvoice.id != credit_id)
    done_net = {rid: (Decimal(n), c) for rid, n, c in db.execute(qn).all()}
    this_net: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    this_cnt: dict[uuid.UUID, int] = defaultdict(int)
    for ln in lines:
        if ln.rectified_line_id:
            this_net[ln.rectified_line_id] += ln.line_net
            this_cnt[ln.rectified_line_id] += 1
    for rid, net in this_net.items():
        prev, prev_cnt = done_net.get(rid, (ZERO, 0))
        # tolerancia de 1 centimo por rectificativa que toca la linea (redondeos de cantidades parciales)
        if prev + net > orig[rid].line_net + Decimal("0.01") * (prev_cnt + this_cnt[rid]):
            raise _err(422, "CREDIT_EXCEEDS_INVOICED", "lines", "El importe rectificado supera el facturado")
    for idx, ln in enumerate(lines):
        if (
            ln.rectified_line_id
            and Decimal(done.get(ln.rectified_line_id, 0)) + asked[ln.rectified_line_id]
            > orig[ln.rectified_line_id].quantity
        ):
            raise _err(
                422, "CREDIT_EXCEEDS_INVOICED", f"lines[{idx}].quantity", "La cantidad rectificada supera la facturada"
            )


def _payload(db: Session, i: SalesInvoice, partner: Partner) -> dict[str, Any]:
    taxes = (
        {t.id: t for t in db.execute(select(Tax).where(Tax.id.in_([x.tax_id for x in i.taxes]))).scalars()}
        if i.taxes
        else {}
    )
    products = {
        x.id: x
        for x in db.execute(
            select(Product).where(Product.id.in_([ln.product_id for ln in i.lines if ln.product_id]))
        ).scalars()
    }
    rate = i.exchange_rate
    rect = db.get(SalesInvoice, i.rectified_invoice_id) if i.rectified_invoice_id else None
    return {
        "invoice_id": i.id,
        "type": i.invoice_type,
        "number": i.number,
        "date": i.invoice_date,
        "due_date": i.due_date,
        "currency_code": i.currency_code,
        "exchange_rate": rate,
        "partner": {"id": partner.id, "code": partner.code, "name": partner.name, "tax_id": partner.tax_id},
        "salesperson_id": i.salesperson_id,
        "rectified_invoice": {"id": rect.id, "number": rect.number} if rect else None,
        "reason": i.rectification_reason,
        "amounts": {
            "document": {"net": i.amount_net, "tax": i.amount_tax, "total": i.amount_total},
            "base": {"net": i.amount_net * rate, "tax": i.amount_tax * rate, "total": i.amount_total * rate},
        },
        "tax_breakdown": [
            {
                "tax_id": x.tax_id,
                "name": x.tax_name,
                "rate": x.tax_rate,
                "ledger_account_code": taxes[x.tax_id].ledger_account_code if x.tax_id in taxes else None,
                "base": x.base_amount,
                "amount": x.tax_amount,
            }
            for x in i.taxes
        ],
        "lines": [
            {
                "line_id": ln.id,
                "product_id": ln.product_id,
                "sku": products[ln.product_id].sku if ln.product_id else None,
                "category_id": products[ln.product_id].category_id if ln.product_id else None,
                "description": ln.description,
                "quantity": ln.quantity,
                "net": ln.line_net,
                "order_line_id": ln.order_line_id,
                "delivery_line_id": ln.delivery_line_id,
                "rectified_line_id": ln.rectified_line_id,
            }
            for ln in i.lines
        ],
        "installments": [{"due_date": x.due_date, "amount": x.amount} for x in i.installments],
    }


def confirm_invoice(p: Principal, iid: uuid.UUID, version: int, series_id: uuid.UUID | None = None) -> InvoiceOut:
    db = p.db
    i = load_invoice(db, iid)
    check_version(i, version)
    if i.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede confirmar una factura en borrador")
    if not i.lines:
        raise AppError(
            422, "EMPTY_INVOICE", "La factura no tiene lineas", errors=[FieldError(field="lines", code="REQUIRED")]
        )
    partner = sc.load_customer(db, i.partner_id)
    orig: SalesInvoice | None = None
    if i.invoice_type == "credit_note":
        assert i.rectified_invoice_id is not None
        orig = load_invoice(db, i.rectified_invoice_id, lock=True)
        if orig.status != "confirmed":
            raise conflict("INVOICE_NOT_CONFIRMED", "La factura rectificada no esta confirmada")
        _check_credit_date(i, orig)
    locked = _check_quantities(db, i)
    t = totals_from_rows(db, i.lines, i.prices_include_tax)
    if i.invoice_type == "invoice":
        if i.due_date is not None:  # vencimiento manual (due_date_override)
            rows = [(i.due_date, t.total)] if t.total > 0 else []
        else:
            rows = build_installments(db, i.payment_term_id, i.invoice_date, t.total)
        for n, (due, amount) in enumerate(rows, 1):
            i.installments.append(
                SalesInvoiceInstallment(
                    id=uuid7(), company_id=i.company_id, seq=n, due_date=due, amount=amount, amount_residual=amount
                )
            )
    for b in t.breakdown:
        i.taxes.append(
            SalesInvoiceTax(
                company_id=i.company_id,
                tax_id=b.tax.id,
                tax_name=b.tax.name,
                tax_rate=b.tax.rate,
                base_amount=b.base,
                tax_amount=b.amount,
            )
        )
    flush_checked(db)
    _check_series(
        db, series_id, i.invoice_type
    )  # el borrador no guarda serie (sales_invoices: serie NULL hasta confirmar)
    num = new_number(db, SERIES_TYPE[i.invoice_type], i.invoice_date, series_id=series_id, enforce_date_order=True)
    snapshot = partner_snapshot(db, partner, i.billing_address_id)
    i.series_id, i.fiscal_year_id, i.number_seq, i.number = (
        num.series_id,
        num.fiscal_year_id,
        num.number_seq,
        num.number,
    )
    i.partner_snapshot = snapshot
    i.amount_net, i.amount_tax, i.amount_total = t.net, t.tax, t.total
    if i.invoice_type == "invoice":
        i.due_date = max((x.due_date for x in i.installments), default=i.invoice_date)
        i.amount_residual = t.total
    else:
        i.due_date = i.invoice_date
        i.amount_residual = t.total  # se rebaja al aplicar el abono
    refresh_payment_status(i)
    i.status = "confirmed"
    i.confirmed_at = utcnow()
    i.confirmed_by = p.user.id
    orders: dict[uuid.UUID, uuid.UUID] = {}
    for ln in i.lines:
        if ln.order_line_id and i.invoice_type == "invoice":
            locked[ln.order_line_id].qty_invoiced += ln.quantity
            orders[locked[ln.order_line_id].order_id] = locked[ln.order_line_id].order_id
    flush_checked(db)
    for oid in orders.values():
        refresh_statuses(db, load_order_fresh(db, oid))
    if orig is not None:
        _apply_credit(db, p, i, orig)
    flush_checked(db)
    emit(
        db,
        "SalesInvoiceConfirmed" if i.invoice_type == "invoice" else "SalesCreditNoteConfirmed",
        "sales_invoice",
        i.id,
        _payload(db, i, partner),
    )
    return invoice_out(db, load_invoice(db, i.id))


def load_order_fresh(db: Session, oid: uuid.UUID) -> SalesOrder:
    from erp.modules.sales.orders_service import load_order

    return load_order(db, oid)


def _apply_credit(db: Session, p: Principal, credit: SalesInvoice, orig: SalesInvoice) -> None:
    """RC-23: aplica la rectificativa a la original (min(total, pendiente)); el resto queda a favor del cliente."""
    applied = min(credit.amount_total, orig.amount_residual)
    if applied <= 0:
        return
    db.add(
        CreditAllocation(
            id=uuid7(),
            company_id=credit.company_id,
            credit_note_id=credit.id,
            invoice_id=orig.id,
            partner_id=credit.partner_id,
            amount=applied,
            created_by=p.user.id,
        )
    )
    orig.amount_residual -= applied
    apply_to_installments(orig, applied)
    refresh_payment_status(orig)
    credit.amount_residual = credit.amount_total - applied
    refresh_payment_status(credit)


def apply_pending_credits(db: Session, user_id: uuid.UUID | None, inv: SalesInvoice) -> None:
    """R5: al volver a tener pendiente una factura (p. ej. se anula un cobro), las rectificativas confirmadas que
    tenian saldo a favor sin compensar se aplican automaticamente, la mas antigua primero."""
    if inv.invoice_type != "invoice" or inv.amount_residual <= 0:
        return
    credits = (
        db.execute(
            select(SalesInvoice)
            .where(
                SalesInvoice.rectified_invoice_id == inv.id,
                SalesInvoice.invoice_type == "credit_note",
                SalesInvoice.status == "confirmed",
                SalesInvoice.amount_residual > 0,
            )
            .order_by(SalesInvoice.invoice_date, SalesInvoice.number_seq, SalesInvoice.id)
            .with_for_update()
        )
        .scalars()
        .all()
    )
    for cn in credits:
        take = min(cn.amount_residual, inv.amount_residual)
        if take <= 0:
            break
        db.add(
            CreditAllocation(
                id=uuid7(),
                company_id=cn.company_id,
                credit_note_id=cn.id,
                invoice_id=inv.id,
                partner_id=cn.partner_id,
                amount=take,
                created_by=user_id,
            )
        )
        inv.amount_residual -= take
        apply_to_installments(inv, take)
        cn.amount_residual -= take
        refresh_payment_status(cn)
    refresh_payment_status(inv)


# ------------------------------------------------------------------------------ rectificativas
def create_credit_note(p: Principal, iid: uuid.UUID, data: CreditNoteIn) -> InvoiceOut:
    db = p.db
    orig = load_invoice(db, iid)
    if orig.status != "confirmed" or orig.invoice_type != "invoice":
        raise conflict("INVOICE_NOT_CONFIRMED", "Solo se rectifica una factura confirmada")
    olines = {ln.id: ln for ln in orig.lines}
    done = dict(
        db.execute(
            select(SalesInvoiceLine.rectified_line_id, func.sum(SalesInvoiceLine.quantity))
            .join(SalesInvoice, SalesInvoice.id == SalesInvoiceLine.invoice_id)
            .where(SalesInvoiceLine.rectified_line_id.in_(list(olines)), SalesInvoice.status == "confirmed")
            .group_by(SalesInvoiceLine.rectified_line_id)
        ).all()
    )
    chosen: list[tuple[SalesInvoiceLine, Decimal, Decimal | None]] = []
    if data.mode == "full":
        for ln in orig.lines:
            left = ln.quantity - Decimal(done.get(ln.id, 0))
            if left > 0:
                chosen.append((ln, left, None))
    else:
        if not data.lines:
            raise _err(422, "REQUIRED", "lines", "Una rectificativa parcial necesita lineas")
        seen: set[uuid.UUID] = set()
        for n, x in enumerate(data.lines):
            found = olines.get(x.invoice_line_id)
            if found is None:
                raise _err(
                    422, "INVALID_REFERENCE", f"lines[{n}].invoice_line_id", "La linea no pertenece a la factura"
                )
            sel = found
            if sel.id in seen:
                raise _err(422, "DUPLICATE_LINE", f"lines[{n}].invoice_line_id", "Linea repetida")
            seen.add(sel.id)
            if x.quantity > sel.quantity - Decimal(done.get(sel.id, 0)):
                raise _err(
                    422,
                    "CREDIT_EXCEEDS_INVOICED",
                    f"lines[{n}].quantity",
                    "La cantidad rectificada supera la facturada",
                )
            chosen.append((sel, x.quantity, x.unit_price))
    if not chosen:
        raise conflict("NOTHING_TO_CREDIT", "La factura ya esta rectificada por completo")
    body = InvoiceIn(
        partner_id=orig.partner_id,
        prices_include_tax=orig.prices_include_tax,
        payment_term_id=orig.payment_term_id,
        payment_method_id=orig.payment_method_id,
        invoice_address_id=orig.billing_address_id,
        delivery_address_id=orig.delivery_address_id,
        salesperson_id=orig.salesperson_id,
        lines=[
            InvoiceLineIn(
                product_id=ln.product_id,
                description=ln.description,
                quantity=q,
                uom_id=ln.uom_id,
                unit_price=price if price is not None else ln.unit_price,
                discount_percent=ln.discount_pct,
                tax_ids=[t.tax_id for t in ln.taxes],
                sequence=n,
            )
            for n, (ln, q, price) in enumerate(chosen, 1)
        ],
    )
    return create_invoice(
        p, body, kind="credit_note", rectified=orig, reason=data.reason, rect_lines=[c[0].id for c in chosen]
    )


# ------------------------------------------------------------------------------ generar
def generate_invoices(p: Principal, data: InvoiceGenerateIn) -> list[InvoiceOut]:
    db = p.db
    wanted = {x.source_line_id: x.quantity for x in data.lines} if data.lines else None
    ids = list(dict.fromkeys(data.source_ids))
    # (pedido, linea de pedido, linea de albaran o None, pendiente)
    cands: list[tuple[SalesOrder, SalesOrderLine, uuid.UUID | None, Decimal]] = []
    if data.source_type == "order":
        orders = list(
            db.execute(
                select(SalesOrder)
                .where(SalesOrder.id.in_(ids))
                .options(selectinload(SalesOrder.lines).selectinload(SalesOrderLine.taxes))
            ).scalars()
        )
        if len(orders) != len(ids):
            raise not_found("Pedido")
        orders.sort(key=lambda x: ids.index(x.id))  # respeta el orden pedido
        if any(o.status != "confirmed" for o in orders):
            raise conflict("ORDER_NOT_CONFIRMED", "El pedido no esta confirmado")
        products = sc.product_types(db, [ln.product_id for o in orders for ln in o.lines])
        drafted = _drafted_by_order_line(db, [ln.id for o in orders for ln in o.lines])
        for o in orders:
            for ln in o.lines:
                base = (
                    ln.qty_delivered
                    if (data.invoice_policy == "delivered" and sc.is_storable(products, ln.product_id))
                    else ln.quantity
                )
                cands.append((o, ln, None, max(base - ln.qty_invoiced - drafted.get(ln.id, ZERO), ZERO)))
        key = {c[1].id: c for c in cands}
    else:
        dels = list(
            db.execute(
                select(SalesDelivery).where(SalesDelivery.id.in_(ids)).options(selectinload(SalesDelivery.lines))
            ).scalars()
        )
        if len(dels) != len(ids):
            raise not_found("Albaran")
        dels.sort(key=lambda x: ids.index(x.id))
        if any(d.status != "validated" for d in dels):
            raise conflict("DELIVERY_NOT_VALIDATED", "Solo se factura desde albaranes validados")
        omap = {
            o.id: o
            for o in db.execute(
                select(SalesOrder)
                .where(SalesOrder.id.in_({d.order_id for d in dels}))
                .options(selectinload(SalesOrder.lines).selectinload(SalesOrderLine.taxes))
            ).scalars()
        }
        dl_ids = [dl.id for d in dels for dl in d.lines]
        billed = dict(
            db.execute(
                select(SalesInvoiceLine.delivery_line_id, func.sum(SalesInvoiceLine.quantity))
                .join(SalesInvoice, SalesInvoice.id == SalesInvoiceLine.invoice_id)
                .where(SalesInvoiceLine.delivery_line_id.in_(dl_ids), SalesInvoice.invoice_type == "invoice")
                .group_by(SalesInvoiceLine.delivery_line_id)
            ).all()
        )
        for d in dels:
            o = omap[d.order_id]
            ol = {x.id: x for x in o.lines}
            for dl in d.lines:
                cands.append((o, ol[dl.order_line_id], dl.id, max(dl.quantity - Decimal(billed.get(dl.id, 0)), ZERO)))
        key = {c[2]: c for c in cands if c[2] is not None}
    if data.lines is not None:
        chosen = []
        for n, (src, qty) in enumerate(wanted.items() if wanted else []):
            c = key.get(src)
            if c is None:
                raise _err(
                    422,
                    "INVALID_REFERENCE",
                    f"lines[{n}].source_line_id",
                    "La linea no pertenece a los documentos indicados",
                )
            if qty > c[3]:
                raise _err(
                    422,
                    "QUANTITY_EXCEEDS_PENDING",
                    f"lines[{n}].quantity",
                    "La cantidad supera lo pendiente de facturar",
                )
            chosen.append((c[0], c[1], c[2], qty))
    else:
        chosen = [c for c in cands if c[3] > 0]
    if not chosen:
        raise conflict("NOTHING_TO_INVOICE", "No hay nada pendiente de facturar")
    by_customer: dict[uuid.UUID, list[Any]] = defaultdict(list)
    for c in chosen:
        by_customer[c[0].partner_id].append(c)
    if len(by_customer) > 1 and not data.group_by_customer:
        raise _err(422, "MIXED_CUSTOMERS", "source_ids", "Los documentos son de clientes distintos: agrupa por cliente")
    out: list[InvoiceOut] = []
    for group in by_customer.values():
        first = group[0][0]
        if len({g[0].prices_include_tax for g in group}) > 1:
            raise _err(422, "MIXED_PRICE_MODE", "source_ids", "Los documentos mezclan precios con y sin impuestos")
        lines = [
            InvoiceLineIn(
                product_id=ol.product_id,
                description=ol.description,
                quantity=qty,
                uom_id=ol.uom_id,
                unit_price=ol.unit_price,
                discount_percent=ol.discount_pct,
                tax_ids=[t.tax_id for t in ol.taxes],
                sequence=n,
                order_line_id=ol.id,
                delivery_line_id=dl_id,
            )
            for n, (_o, ol, dl_id, qty) in enumerate(group, 1)
        ]
        body = InvoiceIn(
            partner_id=first.partner_id,
            date=data.date,
            prices_include_tax=first.prices_include_tax,
            payment_term_id=first.payment_term_id,
            payment_method_id=first.payment_method_id,
            invoice_address_id=first.billing_address_id,
            delivery_address_id=first.delivery_address_id,
            salesperson_id=first.salesperson_id,
            lines=lines,
        )
        out.append(create_invoice(p, body))
    return out


def _drafted_by_order_line(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    if not ids:
        return {}
    rows = db.execute(
        select(SalesInvoiceLine.order_line_id, func.sum(SalesInvoiceLine.quantity))
        .join(SalesInvoice, SalesInvoice.id == SalesInvoiceLine.invoice_id)
        .where(
            SalesInvoiceLine.order_line_id.in_(ids),
            SalesInvoice.status == "draft",
            SalesInvoice.invoice_type == "invoice",
        )
        .group_by(SalesInvoiceLine.order_line_id)
    ).all()
    return {r[0]: Decimal(r[1]) for r in rows if r[0] is not None}


# ------------------------------------------------------------------------------ cobros de una factura
def invoice_payments(db: Session, iid: uuid.UUID) -> list[InvoicePayment]:
    load_invoice(db, iid)
    rows = db.execute(
        select(Payment, PaymentAllocation.amount)
        .join(PaymentAllocation, PaymentAllocation.payment_id == Payment.id)
        .where(PaymentAllocation.sales_invoice_id == iid)
        .order_by(Payment.payment_date, Payment.number)
    ).all()
    from erp.modules.sales.related import payment_ref

    return [InvoicePayment(payment=payment_ref(pay), amount=amt, date=pay.payment_date) for pay, amt in rows]


# ------------------------------------------------------------------------------ listado
def list_stmt(
    db: Session,
    params: ListParams,
    *,
    type_: str | None,
    status: str | None,
    payment_status: str | None,
    customer_id: uuid.UUID | None,
    salesperson_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    due_from: date | None,
    due_to: date | None,
    total_from: Decimal | None,
    total_to: Decimal | None,
    series_id: uuid.UUID | None,
) -> Select[Any]:
    stmt = select(SalesInvoice, Partner.code.label("pcode"), Partner.name.label("pname")).join(
        Partner, Partner.id == SalesInvoice.partner_id
    )
    overdue = exists().where(
        SalesInvoiceInstallment.invoice_id == SalesInvoice.id,
        SalesInvoiceInstallment.due_date < today(db),
        SalesInvoiceInstallment.amount_residual > 0,
    )
    for col, val in (
        (SalesInvoice.invoice_type, type_),
        (SalesInvoice.status, status),
        (SalesInvoice.partner_id, customer_id),
        (SalesInvoice.salesperson_id, salesperson_id),
        (SalesInvoice.series_id, series_id),
    ):
        if val:
            stmt = stmt.where(col == val)
    if payment_status == "overdue":
        stmt = stmt.where(SalesInvoice.status == "confirmed", SalesInvoice.invoice_type == "invoice", overdue)
    elif payment_status:
        stmt = stmt.where(SalesInvoice.status == "confirmed", SalesInvoice.payment_status == payment_status)
        if payment_status in ("pending", "partial"):
            stmt = stmt.where(~overdue)
    ranges: list[tuple[Any, Any, Any]] = [
        (SalesInvoice.invoice_date, date_from, date_to),
        (SalesInvoice.due_date, due_from, due_to),
        (SalesInvoice.amount_total, total_from, total_to),
    ]
    for col2, lo, hi in ranges:
        if lo is not None:
            stmt = stmt.where(col2 >= lo)
        if hi is not None:
            stmt = stmt.where(col2 <= hi)
    if params.q:
        stmt = stmt.where(or_(ilike_any(params.q, SalesInvoice.number, Partner.name, Partner.code)))
    return apply_sort(stmt, params, SORTABLE, ["-date", "-created_at"], SalesInvoice.id)


def list_items(db: Session, rows: list[Any]) -> list[InvoiceListItem]:
    users = user_refs(db, [r.SalesInvoice.salesperson_id for r in rows])
    ids = [
        r.SalesInvoice.id
        for r in rows
        if r.SalesInvoice.status == "confirmed"
        and r.SalesInvoice.invoice_type == "invoice"
        and r.SalesInvoice.amount_residual > 0
    ]
    over: set[uuid.UUID] = set()
    if ids:
        over = {
            x
            for (x,) in db.execute(
                select(SalesInvoiceInstallment.invoice_id)
                .where(
                    SalesInvoiceInstallment.invoice_id.in_(ids),
                    SalesInvoiceInstallment.due_date < today(db),
                    SalesInvoiceInstallment.amount_residual > 0,
                )
                .distinct()
            ).all()
        }
    return [
        InvoiceListItem(
            id=i.id,
            number=i.number,
            status=i.status,
            date=i.invoice_date,
            partner=PartnerRef(id=i.partner_id, code=r.pcode, name=r.pname),
            total=i.amount_total,
            currency_code=i.currency_code,
            version=i.version,
            type=i.invoice_type,
            due_date=i.due_date,
            payment_status="overdue" if i.id in over else i.payment_status,
            amount_residual=i.amount_residual,
            salesperson=users.get(i.salesperson_id) if i.salesperson_id else None,
        )
        for r in rows
        for i in [r.SalesInvoice]
    ]
