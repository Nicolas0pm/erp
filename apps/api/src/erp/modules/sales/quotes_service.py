"""Presupuestos (RF-VEN-001/002/003): draft -> sent -> accepted | rejected | cancelled; `expired` se calcula."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.masterdata.models import Partner
from erp.modules.sales import common as sc
from erp.modules.sales.models import (
    SalesOrder,
    SalesQuote,
    SalesQuoteLine,
    SalesQuoteLineTax,
)
from erp.modules.sales.schemas import (
    QuoteIn,
    QuoteListItem,
    QuoteOut,
    QuotePatch,
)
from erp.shared.commercial import (
    DocumentLineIn,
    DocumentLineOut,
    PartnerRef,
    check_address,
    check_currency,
    check_payment_refs,
    default_billing_address,
    doc_context,
    partner_snapshot,
    resolve_lines,
    today,
)
from erp.shared.dbutil import check_version, flush_checked, user_refs
from erp.shared.docutil import check_same_fiscal_year, new_number
from erp.shared.errors import AppError, FieldError, conflict, not_found, unprocessable
from erp.shared.ids import uuid7
from erp.shared.pagination import ListParams, apply_sort, ilike_any
from erp.shared.security import Principal

SORTABLE = {
    "number": SalesQuote.number,
    "date": SalesQuote.quote_date,
    "valid_until": SalesQuote.valid_until,
    "total": SalesQuote.amount_total,
    "status": SalesQuote.status,
    "created_at": SalesQuote.created_at,
}


def load_quote(db: Session, qid: uuid.UUID) -> SalesQuote:
    q = db.execute(
        select(SalesQuote)
        .where(SalesQuote.id == qid)
        .options(selectinload(SalesQuote.lines).selectinload(SalesQuoteLine.taxes))
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if q is None:
        raise not_found("Presupuesto")
    return q


def effective_status(db: Session, q: SalesQuote) -> str:
    return "expired" if q.status == "sent" and q.valid_until < today(db) else q.status


def linked_order_id(db: Session, quote_id: uuid.UUID) -> uuid.UUID | None:
    return db.execute(
        select(SalesOrder.id).where(SalesOrder.quote_id == quote_id, SalesOrder.status != "cancelled")
    ).scalar_one_or_none()


def quote_out(db: Session, q: SalesQuote) -> QuoteOut:
    outs, _ = sc.line_outs(db, q)
    order_id = linked_order_id(db, q.id)
    return QuoteOut(
        **sc.header_fields(
            db, q, number=q.number, date_=q.quote_date, related=_related(db, order_id), partner_raw=q.partner_snapshot
        ),
        valid_until=q.valid_until,
        effective_status=effective_status(db, q),
        order_id=order_id,
        reject_reason=q.reject_reason,
        salesperson=sc.user_ref_of(db, q.salesperson_id),
        lines=[DocumentLineOut(**f) for _, f in outs],
    )


def _related(db: Session, order_id: uuid.UUID | None) -> list[Any]:
    from erp.shared.commercial import RelatedDocRef

    if order_id is None:
        return []
    o = db.get(SalesOrder, order_id)
    assert o is not None
    return [RelatedDocRef(type="sales_order", id=o.id, number=o.number, status=o.status, date=o.order_date)]


def get_quote(db: Session, qid: uuid.UUID) -> QuoteOut:
    return quote_out(db, load_quote(db, qid))


def _set_lines(db: Session, q: SalesQuote, lines: list[DocumentLineIn]) -> None:
    sc.set_lines(
        db,
        q,
        resolve_lines(db, lines, scope="sale"),
        line_cls=SalesQuoteLine,
        tax_cls=SalesQuoteLineTax,
        parent_fk="quote_id",
    )


def create_quote(p: Principal, data: QuoteIn) -> QuoteOut:
    db = p.db
    check_currency(db, data.currency_code)
    partner = sc.load_customer(db, data.partner_id)
    d = data.date or today(db)
    if data.valid_until < d:
        raise unprocessable("valid_until", "MUST_BE_GREATER_OR_EQUAL", "La validez no puede ser anterior a la fecha")
    term = data.payment_term_id or partner.customer_payment_term_id
    method = data.payment_method_id or partner.customer_payment_method_id
    check_payment_refs(db, term, method)
    check_address(db, partner.id, data.invoice_address_id, "invoice_address_id")
    check_address(db, partner.id, data.delivery_address_id, "delivery_address_id")
    pit = data.prices_include_tax if data.prices_include_tax is not None else doc_context(db).default_prices_include_tax
    resolved = resolve_lines(db, data.lines, scope="sale")
    num = new_number(db, "sales_quote", d)
    q = SalesQuote(
        id=uuid7(),
        company_id=p.active_company,
        series_id=num.series_id,
        fiscal_year_id=num.fiscal_year_id,
        number_seq=num.number_seq,
        number=num.number,
        partner_id=partner.id,
        quote_date=d,
        valid_until=data.valid_until,
        status="draft",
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
    q.lines = []
    db.add(q)
    flush_checked(db)
    del resolved
    _set_lines(db, q, data.lines)
    flush_checked(db)
    return quote_out(db, load_quote(db, q.id))


def update_quote(p: Principal, qid: uuid.UUID, data: QuotePatch) -> QuoteOut:
    db = p.db
    q = load_quote(db, qid)
    check_version(q, data.version)
    if q.status not in ("draft", "sent"):
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede modificar un presupuesto en borrador o enviado")
    sent = data.model_fields_set
    if "currency_code" in sent:
        check_currency(db, data.currency_code)
    partner = db.get(Partner, q.partner_id)
    assert partner is not None
    if data.partner_id is not None and data.partner_id != q.partner_id:
        partner = sc.load_customer(db, data.partner_id)
        q.partner_id = partner.id
        q.billing_address_id = default_billing_address(db, partner.id)
        q.delivery_address_id = None
    if data.date is not None and data.date != q.quote_date:
        check_same_fiscal_year(db, q.fiscal_year_id, data.date)
        q.quote_date = data.date
    if data.valid_until is not None:
        q.valid_until = data.valid_until
    if q.valid_until < q.quote_date:
        raise unprocessable("valid_until", "MUST_BE_GREATER_OR_EQUAL", "La validez no puede ser anterior a la fecha")
    if "payment_term_id" in sent or "payment_method_id" in sent:
        term = data.payment_term_id if "payment_term_id" in sent else q.payment_term_id
        method = data.payment_method_id if "payment_method_id" in sent else q.payment_method_id
        check_payment_refs(db, term, method)
        q.payment_term_id, q.payment_method_id = term, method
    if "invoice_address_id" in sent:
        check_address(db, partner.id, data.invoice_address_id, "invoice_address_id")
        q.billing_address_id = data.invoice_address_id
    if "delivery_address_id" in sent:
        check_address(db, partner.id, data.delivery_address_id, "delivery_address_id")
        q.delivery_address_id = data.delivery_address_id
    if "salesperson_id" in sent:
        q.salesperson_id = sc.check_salesperson(db, data.salesperson_id)
    for f in ("notes", "internal_notes"):
        if f in sent:
            setattr(q, f, getattr(data, f))
    if data.prices_include_tax is not None:
        q.prices_include_tax = data.prices_include_tax
    if data.lines is not None:
        _set_lines(db, q, data.lines)
    elif data.prices_include_tax is not None:
        from erp.shared.commercial import totals_from_rows

        t = totals_from_rows(db, q.lines, q.prices_include_tax)
        q.amount_net, q.amount_tax, q.amount_total = t.net, t.tax, t.total
    if q.status == "sent":  # editar un presupuesto enviado lo devuelve a borrador
        q.status = "draft"
    flush_checked(db)
    return quote_out(db, load_quote(db, q.id))


def _transition(db: Session, qid: uuid.UUID, version: int, allowed: tuple[str, ...], new: str) -> SalesQuote:
    q = load_quote(db, qid)
    check_version(q, version)
    if q.status not in allowed:
        raise conflict("INVALID_STATE_TRANSITION", f"No se puede pasar de {q.status} a {new}")
    q.status = new
    return q


def send_quote(p: Principal, qid: uuid.UUID, version: int) -> QuoteOut:
    q = load_quote(p.db, qid)
    check_version(q, version)
    if q.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se envia un presupuesto en borrador")
    if not q.lines:
        raise AppError(
            422, "EMPTY_QUOTE", "El presupuesto no tiene lineas", errors=[FieldError(field="lines", code="REQUIRED")]
        )
    partner = sc.load_customer(p.db, q.partner_id)
    q.partner_snapshot = partner_snapshot(p.db, partner, q.billing_address_id)
    q.status = "sent"
    flush_checked(p.db)
    return quote_out(p.db, load_quote(p.db, q.id))


def accept_quote(p: Principal, qid: uuid.UUID, version: int) -> QuoteOut:
    q = load_quote(p.db, qid)
    check_version(q, version)
    if q.status != "sent":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se acepta un presupuesto enviado")
    if q.valid_until < today(p.db):
        raise conflict("QUOTE_EXPIRED", "El presupuesto ha caducado: reabrelo con una nueva validez")
    q.status = "accepted"
    flush_checked(p.db)
    return quote_out(p.db, load_quote(p.db, q.id))


def reject_quote(p: Principal, qid: uuid.UUID, version: int, reason: str | None) -> QuoteOut:
    q = _transition(p.db, qid, version, ("sent",), "rejected")
    q.reject_reason = reason
    flush_checked(p.db)
    return quote_out(p.db, load_quote(p.db, q.id))


def reopen_quote(p: Principal, qid: uuid.UUID, version: int, valid_until: date) -> QuoteOut:
    q = _transition(p.db, qid, version, ("sent", "rejected"), "draft")
    if valid_until < q.quote_date:
        raise unprocessable("valid_until", "MUST_BE_GREATER_OR_EQUAL", "La validez no puede ser anterior a la fecha")
    q.valid_until = valid_until
    q.reject_reason = None
    flush_checked(p.db)
    return quote_out(p.db, load_quote(p.db, q.id))


def cancel_quote(p: Principal, qid: uuid.UUID, version: int) -> QuoteOut:
    if linked_order_id(p.db, qid) is not None:
        raise conflict("ALREADY_CONVERTED", "El presupuesto ya se convirtio en pedido")
    q = _transition(p.db, qid, version, ("draft", "sent", "accepted"), "cancelled")
    flush_checked(p.db)
    return quote_out(p.db, load_quote(p.db, q.id))


def duplicate_quote(p: Principal, qid: uuid.UUID) -> QuoteOut:
    db = p.db
    src = load_quote(db, qid)
    d = today(db)
    body = QuoteIn(
        partner_id=src.partner_id,
        date=d,
        valid_until=max(src.valid_until, d),
        prices_include_tax=src.prices_include_tax,
        payment_term_id=src.payment_term_id,
        payment_method_id=src.payment_method_id,
        invoice_address_id=src.billing_address_id,
        delivery_address_id=src.delivery_address_id,
        notes=src.notes,
        internal_notes=src.internal_notes,
        salesperson_id=src.salesperson_id,
        lines=[
            DocumentLineIn(
                product_id=ln.product_id,
                description=ln.description,
                quantity=ln.quantity,
                uom_id=ln.uom_id,
                unit_price=ln.unit_price,
                discount_percent=ln.discount_pct,
                tax_ids=[t.tax_id for t in ln.taxes],
                sequence=ln.line_no,
            )
            for ln in src.lines
        ],
    )
    return create_quote(p, body)


# ------------------------------------------------------------------------------ listado
def list_stmt(
    db: Session,
    params: ListParams,
    *,
    status: str | None,
    customer_id: uuid.UUID | None,
    salesperson_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    total_from: Decimal | None,
    total_to: Decimal | None,
) -> Select[Any]:
    stmt = select(SalesQuote, Partner.code.label("pcode"), Partner.name.label("pname")).join(
        Partner, Partner.id == SalesQuote.partner_id
    )
    if status == "expired":
        stmt = stmt.where(SalesQuote.status == "sent", SalesQuote.valid_until < today(db))
    elif status == "sent":
        stmt = stmt.where(SalesQuote.status == "sent", SalesQuote.valid_until >= today(db))
    elif status:
        stmt = stmt.where(SalesQuote.status == status)
    if customer_id:
        stmt = stmt.where(SalesQuote.partner_id == customer_id)
    if salesperson_id:
        stmt = stmt.where(SalesQuote.salesperson_id == salesperson_id)
    for col, lo, hi in (
        (SalesQuote.quote_date, date_from, date_to),
        (SalesQuote.amount_total, total_from, total_to),
    ):
        if lo is not None:
            stmt = stmt.where(col >= lo)
        if hi is not None:
            stmt = stmt.where(col <= hi)
    if params.q:
        stmt = stmt.where(or_(ilike_any(params.q, SalesQuote.number, Partner.name, Partner.code)))
    return apply_sort(stmt, params, SORTABLE, ["-date", "-number"], SalesQuote.id)


def list_items(db: Session, rows: list[Any]) -> list[QuoteListItem]:
    t = today(db)
    users = user_refs(db, [r.SalesQuote.salesperson_id for r in rows])
    out = []
    for r in rows:
        q = r.SalesQuote
        out.append(
            QuoteListItem(
                id=q.id,
                number=q.number,
                status=q.status,
                date=q.quote_date,
                partner=PartnerRef(id=q.partner_id, code=r.pcode, name=r.pname),
                total=q.amount_total,
                currency_code=q.currency_code,
                version=q.version,
                valid_until=q.valid_until,
                effective_status="expired" if q.status == "sent" and q.valid_until < t else q.status,
                salesperson=users.get(q.salesperson_id) if q.salesperson_id else None,
            )
        )
    return out
