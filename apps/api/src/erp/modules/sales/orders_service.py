"""Pedidos de venta (RF-VEN-004): draft -> confirmed (con reservas) | cancelled. Entrega y facturacion son estados derivados.

RC-27: el pedido de venta no tiene `close` en el MVP (se completa por entrega y factura); el estado `closed` del esquema no se usa.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.masterdata.models import Partner
from erp.modules.sales import common as sc
from erp.modules.sales import reservations as rsv
from erp.modules.sales.models import (
    SalesDelivery,
    SalesInvoiceLine,
    SalesOrder,
    SalesOrderLine,
    SalesOrderLineTax,
    SalesQuote,
)
from erp.modules.sales.schemas import (
    OrderIn,
    OrderLineOut,
    OrderListItem,
    OrderOut,
    OrderPatch,
    OrderPendingLine,
    QuoteConvertIn,
)
from erp.shared.commercial import (
    PartnerRef,
    RelatedDocRef,
    check_address,
    check_currency,
    check_payment_refs,
    default_billing_address,
    doc_context,
    load_settings_warehouse,
    partner_snapshot,
    resolve_lines,
    today,
    totals_from_rows,
)
from erp.shared.dbutil import check_version, flush_checked, user_refs
from erp.shared.docutil import check_same_fiscal_year, load_warehouse, new_number, warehouse_ref
from erp.shared.errors import AppError, FieldError, conflict, not_found, unprocessable
from erp.shared.ids import uuid7
from erp.shared.pagination import ListParams, apply_sort, ilike_any
from erp.shared.security import Principal

ZERO = Decimal(0)
SORTABLE = {
    "number": SalesOrder.number,
    "date": SalesOrder.order_date,
    "promised_date": SalesOrder.promised_date,
    "total": SalesOrder.amount_total,
    "status": SalesOrder.status,
    "created_at": SalesOrder.created_at,
}


def load_order(db: Session, oid: uuid.UUID, *, lock: bool = False) -> SalesOrder:
    q = (
        select(SalesOrder)
        .where(SalesOrder.id == oid)
        .options(selectinload(SalesOrder.lines).selectinload(SalesOrderLine.taxes))
        .execution_options(populate_existing=True)
    )
    if lock:
        q = q.with_for_update(of=SalesOrder)
    o = db.execute(q).scalar_one_or_none()
    if o is None:
        raise not_found("Pedido")
    return o


def _related(db: Session, o: SalesOrder) -> list[RelatedDocRef]:
    from erp.modules.sales.related import related_of

    origin, targets = related_of(db, "sales_order", o.id)
    return origin + targets


def order_out(db: Session, o: SalesOrder) -> OrderOut:
    outs, _ = sc.line_outs(db, o)
    products = sc.product_types(db, [ln.product_id for ln in o.lines])
    res = rsv.active_by_line(db, [ln.id for ln in o.lines])
    lines = []
    for ln, f in outs:
        store = sc.is_storable(products, ln.product_id)
        reserved = ZERO
        if store and ln.id in res:
            reserved = res[ln.id].quantity / rsv.factor_of(db, ln, products[ln.product_id])
        lines.append(
            OrderLineOut(
                **f,
                qty_delivered=ln.qty_delivered,
                qty_invoiced=ln.qty_invoiced,
                qty_reserved=reserved,
                quote_line_id=ln.quote_line_id,
                deliverable=store,
            )
        )
    return OrderOut(
        **sc.header_fields(
            db, o, number=o.number, date_=o.order_date, related=_related(db, o), partner_raw=o.partner_snapshot
        ),
        warehouse=warehouse_ref(db, o.warehouse_id),
        promised_date=o.promised_date,
        quote_id=o.quote_id,
        delivery_status=o.delivery_status,
        invoice_status=o.invoice_status,
        cancel_reason=o.cancel_reason,
        salesperson=sc.user_ref_of(db, o.salesperson_id),
        lines=lines,
    )


def get_order(db: Session, oid: uuid.UUID) -> OrderOut:
    return order_out(db, load_order(db, oid))


def refresh_statuses(db: Session, o: SalesOrder) -> None:
    """delivery_status e invoice_status derivados de las lineas (los servicios cuentan como entregados)."""
    products = sc.product_types(db, [ln.product_id for ln in o.lines])
    deliverable = [ln for ln in o.lines if sc.is_storable(products, ln.product_id)]
    if all(ln.qty_delivered >= ln.quantity for ln in deliverable):
        o.delivery_status = "delivered"
    elif any(ln.qty_delivered > 0 for ln in deliverable):
        o.delivery_status = "partial"
    else:
        o.delivery_status = "pending"
    if o.lines and all(ln.qty_invoiced >= ln.quantity for ln in o.lines):
        o.invoice_status = "invoiced"
    elif any(ln.qty_invoiced > 0 for ln in o.lines):
        o.invoice_status = "partial"
    else:
        o.invoice_status = "pending"


# ------------------------------------------------------------------------------ operaciones
def _set_lines(db: Session, o: SalesOrder, lines: list[Any]) -> None:
    def guard(ln: SalesOrderLine) -> None:
        if ln.qty_delivered or ln.qty_invoiced:
            raise conflict("LINE_HAS_PROGRESS", "La linea ya tiene entregas o facturas")

    sc.set_lines(
        db,
        o,
        resolve_lines(db, lines, scope="sale"),
        line_cls=SalesOrderLine,
        tax_cls=SalesOrderLineTax,
        parent_fk="order_id",
        guard=guard,
    )


def create_order(p: Principal, data: OrderIn, quote: SalesQuote | None = None) -> OrderOut:
    db = p.db
    check_currency(db, data.currency_code)
    partner = sc.load_customer(db, data.partner_id)
    load_warehouse(db, data.warehouse_id)
    d = data.date or today(db)
    term = data.payment_term_id or partner.customer_payment_term_id
    method = data.payment_method_id or partner.customer_payment_method_id
    check_payment_refs(db, term, method)
    check_address(db, partner.id, data.invoice_address_id, "invoice_address_id")
    check_address(db, partner.id, data.delivery_address_id, "delivery_address_id")
    pit = data.prices_include_tax if data.prices_include_tax is not None else doc_context(db).default_prices_include_tax
    resolve_lines(db, data.lines, scope="sale")  # valida antes de reservar numero
    num = new_number(db, "sales_order", d)
    o = SalesOrder(
        id=uuid7(),
        company_id=p.active_company,
        series_id=num.series_id,
        fiscal_year_id=num.fiscal_year_id,
        number_seq=num.number_seq,
        number=num.number,
        partner_id=partner.id,
        order_date=d,
        quote_id=quote.id if quote else None,
        warehouse_id=data.warehouse_id,
        promised_date=data.promised_date,
        status="draft",
        delivery_status="pending",
        invoice_status="pending",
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
    o.lines = []
    db.add(o)
    flush_checked(
        db, {"ux_sales_orders_quote": conflict("ALREADY_CONVERTED", "El presupuesto ya se convirtio en pedido")}
    )
    _set_lines(db, o, data.lines)
    if quote is not None:
        db.flush()
        for ln, ql in zip(o.lines, quote.lines, strict=True):
            ln.quote_line_id = ql.id
    flush_checked(db)
    return order_out(db, load_order(db, o.id))


def convert_quote(p: Principal, qid: uuid.UUID, data: QuoteConvertIn) -> OrderOut:
    from erp.modules.sales.quotes_service import linked_order_id, load_quote

    db = p.db
    q = load_quote(db, qid)
    check_version(q, data.version)
    if linked_order_id(db, q.id) is not None:
        raise conflict("ALREADY_CONVERTED", "El presupuesto ya se convirtio en pedido")
    if q.status != "accepted":
        raise conflict("QUOTE_NOT_ACCEPTED", "Solo se convierte un presupuesto aceptado")
    wid = data.warehouse_id or load_settings_warehouse(db)
    if wid is None:
        raise unprocessable("warehouse_id", "REQUIRED", "Indica el almacen (no hay uno por defecto)")
    from erp.shared.commercial import DocumentLineIn

    body = OrderIn(
        partner_id=q.partner_id,
        warehouse_id=wid,
        promised_date=data.promised_date,
        prices_include_tax=q.prices_include_tax,
        payment_term_id=q.payment_term_id,
        payment_method_id=q.payment_method_id,
        invoice_address_id=q.billing_address_id,
        delivery_address_id=q.delivery_address_id,
        notes=q.notes,
        internal_notes=q.internal_notes,
        salesperson_id=q.salesperson_id,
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
            for ln in q.lines
        ],
    )
    return create_order(p, body, quote=q)


def _require_draft(o: SalesOrder) -> None:
    if o.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede modificar un pedido en borrador")


def update_order(p: Principal, oid: uuid.UUID, data: OrderPatch) -> OrderOut:
    db = p.db
    o = load_order(db, oid)
    check_version(o, data.version)
    _require_draft(o)
    sent = data.model_fields_set
    if "currency_code" in sent:
        check_currency(db, data.currency_code)
    partner = db.get(Partner, o.partner_id)
    assert partner is not None
    if data.partner_id is not None and data.partner_id != o.partner_id:
        if o.quote_id:
            raise conflict("QUOTE_LINKED", "El cliente de un pedido creado desde presupuesto no se cambia")
        partner = sc.load_customer(db, data.partner_id)
        o.partner_id = partner.id
        o.billing_address_id = default_billing_address(db, partner.id)
        o.delivery_address_id = None
    if data.warehouse_id is not None:
        load_warehouse(db, data.warehouse_id)
        o.warehouse_id = data.warehouse_id
    if data.date is not None and data.date != o.order_date:
        check_same_fiscal_year(db, o.fiscal_year_id, data.date)
        o.order_date = data.date
    if "promised_date" in sent:
        o.promised_date = data.promised_date
    if "payment_term_id" in sent or "payment_method_id" in sent:
        term = data.payment_term_id if "payment_term_id" in sent else o.payment_term_id
        method = data.payment_method_id if "payment_method_id" in sent else o.payment_method_id
        check_payment_refs(db, term, method)
        o.payment_term_id, o.payment_method_id = term, method
    if "invoice_address_id" in sent:
        check_address(db, partner.id, data.invoice_address_id, "invoice_address_id")
        o.billing_address_id = data.invoice_address_id
    if "delivery_address_id" in sent:
        check_address(db, partner.id, data.delivery_address_id, "delivery_address_id")
        o.delivery_address_id = data.delivery_address_id
    if "salesperson_id" in sent:
        o.salesperson_id = sc.check_salesperson(db, data.salesperson_id)
    for f in ("notes", "internal_notes"):
        if f in sent:
            setattr(o, f, getattr(data, f))
    if data.prices_include_tax is not None:
        o.prices_include_tax = data.prices_include_tax
    if data.lines is not None:
        _set_lines(db, o, data.lines)
    elif data.prices_include_tax is not None:
        t = totals_from_rows(db, o.lines, o.prices_include_tax)
        o.amount_net, o.amount_tax, o.amount_total = t.net, t.tax, t.total
    flush_checked(db)
    return order_out(db, load_order(db, o.id))


def confirm_order(p: Principal, oid: uuid.UUID, version: int) -> OrderOut:
    db = p.db
    o = load_order(db, oid, lock=True)
    check_version(o, version)
    if o.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede confirmar un pedido en borrador")
    if not o.lines:
        raise AppError(
            422, "EMPTY_ORDER", "El pedido no tiene lineas", errors=[FieldError(field="lines", code="REQUIRED")]
        )
    partner = sc.load_customer(db, o.partner_id)
    load_warehouse(db, o.warehouse_id)
    o.partner_snapshot = partner_snapshot(db, partner, o.billing_address_id)
    o.status = "confirmed"
    refresh_statuses(db, o)
    flush_checked(db)
    rsv.reserve_order(db, o, sc.product_types(db, [ln.product_id for ln in o.lines]))
    return order_out(db, load_order(db, o.id))


def reserve_order(p: Principal, oid: uuid.UUID, version: int) -> OrderOut:
    db = p.db
    o = load_order(db, oid, lock=True)
    check_version(o, version)
    if o.status != "confirmed":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se reserva en un pedido confirmado")
    rsv.reserve_order(db, o, sc.product_types(db, [ln.product_id for ln in o.lines]))
    o.internal_notes = o.internal_notes  # fuerza la version del documento
    from erp.shared.dbutil import bump

    bump(o, "status")
    flush_checked(db)
    return order_out(db, load_order(db, o.id))


def cancel_order(p: Principal, oid: uuid.UUID, version: int, reason: str) -> OrderOut:
    db = p.db
    o = load_order(db, oid, lock=True)
    check_version(o, version)
    if o.status not in ("draft", "confirmed"):
        raise conflict("INVALID_STATE_TRANSITION", "El pedido no se puede anular en su estado actual")
    has_deliveries = db.execute(
        select(SalesDelivery.id).where(SalesDelivery.order_id == o.id, SalesDelivery.status != "cancelled").limit(1)
    ).first()
    has_invoices = db.execute(
        select(SalesInvoiceLine.id)
        .join(SalesOrderLine, SalesOrderLine.id == SalesInvoiceLine.order_line_id)
        .where(SalesOrderLine.order_id == o.id)
        .limit(1)
    ).first()
    if has_deliveries or has_invoices:
        raise conflict("ORDER_HAS_DELIVERIES_OR_INVOICES", "El pedido tiene albaranes o facturas")
    rsv.release_order(db, o)
    o.status = "cancelled"
    o.cancel_reason = reason
    flush_checked(db)
    return order_out(db, load_order(db, o.id))


# ------------------------------------------------------------------------------ pendientes
def pending_lines(db: Session, oid: uuid.UUID, purpose: str) -> list[OrderPendingLine]:
    o = load_order(db, oid)
    products = sc.product_types(db, [ln.product_id for ln in o.lines])
    res = rsv.active_by_line(db, [ln.id for ln in o.lines])
    out: list[OrderPendingLine] = []
    for ln in o.lines:
        store = sc.is_storable(products, ln.product_id)
        if purpose == "delivery":
            if not store:
                continue
            pending = ln.quantity - ln.qty_delivered
        else:
            pending = ln.quantity - ln.qty_invoiced
        reserved = ZERO
        if store and ln.id in res and ln.product_id is not None:
            reserved = res[ln.id].quantity / rsv.factor_of(db, ln, products[ln.product_id])
        prod = products.get(ln.product_id) if ln.product_id else None
        out.append(
            OrderPendingLine(
                order_line_id=ln.id,
                product_id=ln.product_id,
                sku=prod.sku if prod else None,
                description=ln.description,
                uom_id=ln.uom_id,
                ordered=ln.quantity,
                delivered=ln.qty_delivered,
                invoiced=ln.qty_invoiced,
                pending=max(pending, ZERO),
                reserved=reserved,
            )
        )
    return out


# ------------------------------------------------------------------------------ listado
def list_stmt(
    params: ListParams,
    *,
    status: str | None,
    delivery_status: str | None,
    invoice_status: str | None,
    customer_id: uuid.UUID | None,
    salesperson_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    promised_from: date | None,
    promised_to: date | None,
    total_from: Decimal | None,
    total_to: Decimal | None,
) -> Select[Any]:
    stmt = select(SalesOrder, Partner.code.label("pcode"), Partner.name.label("pname")).join(
        Partner, Partner.id == SalesOrder.partner_id
    )
    for col, val in (
        (SalesOrder.status, status),
        (SalesOrder.delivery_status, delivery_status),
        (SalesOrder.invoice_status, invoice_status),
        (SalesOrder.partner_id, customer_id),
        (SalesOrder.salesperson_id, salesperson_id),
    ):
        if val:
            stmt = stmt.where(col == val)
    ranges: list[tuple[Any, Any, Any]] = [
        (SalesOrder.order_date, date_from, date_to),
        (SalesOrder.promised_date, promised_from, promised_to),
        (SalesOrder.amount_total, total_from, total_to),
    ]
    for col, lo, hi in ranges:
        if lo is not None:
            stmt = stmt.where(col >= lo)
        if hi is not None:
            stmt = stmt.where(col <= hi)
    if params.q:
        stmt = stmt.where(or_(ilike_any(params.q, SalesOrder.number, Partner.name, Partner.code)))
    return apply_sort(stmt, params, SORTABLE, ["-date", "-number"], SalesOrder.id)


def list_items(db: Session, rows: list[Any]) -> list[OrderListItem]:
    users = user_refs(db, [r.SalesOrder.salesperson_id for r in rows])
    whs = {w: warehouse_ref(db, w) for w in {r.SalesOrder.warehouse_id for r in rows}}
    return [
        OrderListItem(
            id=o.id,
            number=o.number,
            status=o.status,
            date=o.order_date,
            partner=PartnerRef(id=o.partner_id, code=r.pcode, name=r.pname),
            total=o.amount_total,
            currency_code=o.currency_code,
            version=o.version,
            warehouse=whs[o.warehouse_id],
            promised_date=o.promised_date,
            delivery_status=o.delivery_status,
            invoice_status=o.invoice_status,
            salesperson=users.get(o.salesperson_id) if o.salesperson_id else None,
        )
        for r in rows
        for o in [r.SalesOrder]
    ]
