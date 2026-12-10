"""Ordenes de compra (RF-COM-002): borrador -> confirmada -> recibida parcial/total -> cerrada | anulada."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.masterdata.models import Partner, Product
from erp.modules.purchasing import related as rel
from erp.modules.purchasing.common import (
    RECEIVABLE_STATES,
    check_same_fiscal_year,
    drafted_by_order_line,
    load_warehouse,
    new_number,
    order_progress,
    snapshot_for,
    stamps,
    sync_lines,
    warehouse_ref,
)
from erp.modules.purchasing.models import (
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderLineTax,
    PurchaseReceipt,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from erp.modules.purchasing.schemas import (
    PendingLine,
    PurchaseOrderIn,
    PurchaseOrderLineOut,
    PurchaseOrderListItem,
    PurchaseOrderOut,
    PurchaseOrderPatch,
)
from erp.shared.commercial import (
    PartnerRef,
    ResolvedLine,
    check_address,
    check_currency,
    check_payment_refs,
    default_billing_address,
    doc_context,
    line_fields,
    load_supplier,
    partner_snapshot,
    resolve_lines,
    today,
    totals_for,
    totals_from_rows,
    totals_out,
)
from erp.shared.dbutil import check_version, flush_checked
from erp.shared.errors import AppError, FieldError, conflict, not_found
from erp.shared.ids import uuid7
from erp.shared.money import LineResult
from erp.shared.pagination import ListParams, apply_sort, ilike_any
from erp.shared.security import Principal

ZERO = Decimal(0)
SORTABLE = {
    "number": PurchaseOrder.number,
    "date": PurchaseOrder.order_date,
    "expected_date": PurchaseOrder.expected_date,
    "total": PurchaseOrder.amount_total,
    "status": PurchaseOrder.status,
    "created_at": PurchaseOrder.created_at,
}


# ------------------------------------------------------------------------------ carga y salida
def load_order(db: Session, order_id: uuid.UUID, *, lock: bool = False) -> PurchaseOrder:
    q = (
        select(PurchaseOrder)
        .where(PurchaseOrder.id == order_id)
        .options(selectinload(PurchaseOrder.lines).selectinload(PurchaseOrderLine.taxes))
        .execution_options(populate_existing=True)
    )
    if lock:
        q = q.with_for_update(of=PurchaseOrder)
    o = db.execute(q).scalar_one_or_none()
    if o is None:
        raise not_found("Orden de compra")
    return o


def order_out(db: Session, o: PurchaseOrder) -> PurchaseOrderOut:
    products = _products(db, [ln.product_id for ln in o.lines])
    t = totals_from_rows(db, o.lines, o.prices_include_tax)
    receipt_status, invoice_status = order_progress(db, [o.id])[o.id]
    origin, targets = rel.related_of(db, "purchase_order", o.id)
    line_outs = [
        PurchaseOrderLineOut(
            **line_fields(ln, res),
            qty_received=ln.qty_received,
            qty_invoiced=ln.qty_invoiced,
            receivable=bool(ln.product_id and products[ln.product_id].type == "storable"),
        )
        for ln, res in zip(o.lines, t.lines, strict=True)
    ]
    totals = totals_out(o.currency_code, t)
    totals.subtotal, totals.tax_total, totals.total = o.amount_net, o.amount_tax, o.amount_total
    return PurchaseOrderOut(
        id=o.id,
        number=o.number,
        status=o.status,
        version=o.version,
        partner_id=o.partner_id,
        date=o.order_date,
        currency_code=o.currency_code,
        exchange_rate=o.exchange_rate,
        prices_include_tax=o.prices_include_tax,
        payment_term_id=o.payment_term_id,
        payment_method_id=o.payment_method_id,
        invoice_address_id=o.billing_address_id,
        delivery_address_id=o.delivery_address_id,
        notes=o.notes,
        internal_notes=o.internal_notes,
        partner=snapshot_for(db, o.partner_snapshot, o.partner_id, o.billing_address_id),
        lines=line_outs,
        totals=totals,
        related=origin + targets,
        warehouse=warehouse_ref(db, o.warehouse_id),
        expected_date=o.expected_date,
        receipt_status=receipt_status,
        invoice_status=invoice_status,
        cancel_reason=o.cancel_reason,
        close_reason=o.close_reason,
        **stamps(db, o),
    )


def _products(db: Session, ids: list[uuid.UUID | None]) -> dict[uuid.UUID, Product]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return {p.id: p for p in db.execute(select(Product).where(Product.id.in_(wanted))).scalars()}


def get_order(db: Session, order_id: uuid.UUID) -> PurchaseOrderOut:
    return order_out(db, load_order(db, order_id))


# ------------------------------------------------------------------------------ lineas
def _apply_line(line: PurchaseOrderLine, r: ResolvedLine, res: LineResult, idx: int) -> None:
    line.line_no = idx
    line.product_id = r.product.id if r.product else None
    line.description = r.description
    line.quantity = r.quantity
    line.uom_id = r.uom.id
    line.unit_price = r.unit_price
    line.discount_pct = r.discount_pct
    line.line_net = res.net
    line.taxes = [
        PurchaseOrderLineTax(company_id=line.company_id, tax_id=t.id, tax_name=t.name, tax_rate=t.rate) for t in r.taxes
    ]


def _set_lines(db: Session, o: PurchaseOrder, resolved: list[ResolvedLine]) -> None:
    totals = totals_for(db, resolved, o.prices_include_tax)

    def create(r: ResolvedLine, res: LineResult, idx: int) -> PurchaseOrderLine:
        ln = PurchaseOrderLine(id=uuid7(), company_id=o.company_id, order_id=o.id)
        _apply_line(ln, r, res, idx)
        return ln

    def update(ln: PurchaseOrderLine, r: ResolvedLine, res: LineResult, idx: int) -> None:
        if ln.qty_received or ln.qty_invoiced:
            raise conflict("LINE_HAS_PROGRESS", "La linea ya tiene recepciones o facturas")
        _apply_line(ln, r, res, idx)

    sync_lines(db, o.lines, resolved, totals.lines, create=create, update=update)
    o.amount_net, o.amount_tax, o.amount_total = totals.net, totals.tax, totals.total


# ------------------------------------------------------------------------------ operaciones
def create_order(p: Principal, data: PurchaseOrderIn) -> PurchaseOrderOut:
    db = p.db
    check_currency(db, data.currency_code)
    partner = load_supplier(db, data.partner_id)
    load_warehouse(db, data.warehouse_id)
    d = data.date or today(db)
    term = data.payment_term_id or partner.supplier_payment_term_id
    method = data.payment_method_id or partner.supplier_payment_method_id
    check_payment_refs(db, term, method)
    check_address(db, partner.id, data.invoice_address_id, "invoice_address_id")
    check_address(db, partner.id, data.delivery_address_id, "delivery_address_id")
    pit = data.prices_include_tax if data.prices_include_tax is not None else doc_context(db).default_prices_include_tax
    resolved = resolve_lines(db, data.lines)
    num = new_number(db, "purchase_order", d)
    o = PurchaseOrder(
        id=uuid7(),
        company_id=p.active_company,
        series_id=num.series_id,
        fiscal_year_id=num.fiscal_year_id,
        number_seq=num.number_seq,
        number=num.number,
        partner_id=partner.id,
        order_date=d,
        warehouse_id=data.warehouse_id,
        expected_date=data.expected_date,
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
    )
    db.add(o)
    flush_checked(db)
    _set_lines(db, o, resolved)
    flush_checked(db)
    return order_out(db, load_order(db, o.id))


def _require_draft(o: PurchaseOrder) -> None:
    if o.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede modificar una orden en borrador")


def update_order(p: Principal, order_id: uuid.UUID, data: PurchaseOrderPatch) -> PurchaseOrderOut:
    db = p.db
    o = load_order(db, order_id)
    check_version(o, data.version)
    _require_draft(o)
    sent = data.model_fields_set
    if "currency_code" in sent:
        check_currency(db, data.currency_code)
    partner = db.get(Partner, o.partner_id)
    assert partner is not None
    if data.partner_id is not None and data.partner_id != o.partner_id:
        partner = load_supplier(db, data.partner_id)
        o.partner_id = partner.id
        o.billing_address_id = default_billing_address(db, partner.id)
        o.delivery_address_id = None
    if data.warehouse_id is not None:
        load_warehouse(db, data.warehouse_id)
        o.warehouse_id = data.warehouse_id
    if data.date is not None and data.date != o.order_date:
        check_same_fiscal_year(db, o.fiscal_year_id, data.date)
        o.order_date = data.date
    if "expected_date" in sent:
        o.expected_date = data.expected_date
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
    for f in ("notes", "internal_notes"):
        if f in sent:
            setattr(o, f, getattr(data, f))
    if data.prices_include_tax is not None:
        o.prices_include_tax = data.prices_include_tax
    if data.lines is not None:
        _set_lines(db, o, resolve_lines(db, data.lines))
    elif data.prices_include_tax is not None:
        t = totals_from_rows(db, o.lines, o.prices_include_tax)
        o.amount_net, o.amount_tax, o.amount_total = t.net, t.tax, t.total
    flush_checked(db)
    return order_out(db, load_order(db, o.id))


def confirm_order(p: Principal, order_id: uuid.UUID, version: int) -> PurchaseOrderOut:
    db = p.db
    o = load_order(db, order_id)
    check_version(o, version)
    if o.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede confirmar una orden en borrador")
    if not o.lines:
        raise AppError(
            422, "EMPTY_ORDER", "La orden no tiene lineas", errors=[FieldError(field="lines", code="REQUIRED")]
        )
    partner = load_supplier(db, o.partner_id)
    o.partner_snapshot = partner_snapshot(db, partner, o.billing_address_id)
    o.status = "confirmed"
    flush_checked(db)
    return order_out(db, load_order(db, o.id))


def _has_children(db: Session, order_id: uuid.UUID) -> bool:
    rec = db.execute(
        select(PurchaseReceipt.id)
        .where(PurchaseReceipt.order_id == order_id, PurchaseReceipt.status != "cancelled")
        .limit(1)
    ).first()
    inv = db.execute(
        select(SupplierInvoiceLine.id)
        .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.invoice_id)
        .join(PurchaseOrderLine, PurchaseOrderLine.id == SupplierInvoiceLine.order_line_id)
        .where(PurchaseOrderLine.order_id == order_id, SupplierInvoice.status != "cancelled")
        .limit(1)
    ).first()
    return rec is not None or inv is not None


def cancel_order(p: Principal, order_id: uuid.UUID, version: int, reason: str) -> PurchaseOrderOut:
    db = p.db
    o = load_order(db, order_id, lock=True)
    check_version(o, version)
    if o.status not in ("draft", "confirmed", "received_partial"):
        raise conflict("INVALID_STATE_TRANSITION", "La orden no se puede anular en su estado actual")
    if o.status == "received_partial" or _has_children(db, o.id):
        raise conflict("ORDER_HAS_RECEIPTS_OR_INVOICES", "La orden tiene recepciones o facturas")
    o.status = "cancelled"
    o.cancel_reason = reason
    flush_checked(db)
    return order_out(db, load_order(db, o.id))


def close_order(p: Principal, order_id: uuid.UUID, version: int, reason: str) -> PurchaseOrderOut:
    db = p.db
    o = load_order(db, order_id, lock=True)
    check_version(o, version)
    if o.status not in RECEIVABLE_STATES:
        raise conflict("INVALID_STATE_TRANSITION", "Solo se cierra una orden confirmada o recibida parcialmente")
    o.status = "closed"
    o.close_reason = reason
    flush_checked(db)
    return order_out(db, load_order(db, o.id))


def refresh_status(db: Session, o: PurchaseOrder) -> None:
    """Deriva `received_partial`/`received` de las cantidades de las lineas almacenables (RC-27: `received` es final)."""
    if o.status not in ("confirmed", "received_partial", "received"):
        return
    products = _products(db, [ln.product_id for ln in o.lines])
    rec = [ln for ln in o.lines if ln.product_id and products[ln.product_id].type == "storable"]
    if not rec:
        return
    if all(ln.qty_received >= ln.quantity for ln in rec):
        o.status = "received"
    elif any(ln.qty_received > 0 for ln in rec):
        o.status = "received_partial"
    else:
        o.status = "confirmed"


# ------------------------------------------------------------------------------ pendientes
def pending_lines(db: Session, order_id: uuid.UUID, purpose: str) -> list[PendingLine]:
    o = load_order(db, order_id)
    products = _products(db, [ln.product_id for ln in o.lines])
    out: list[PendingLine] = []
    drafted = drafted_by_order_line(db, [ln.id for ln in o.lines]) if purpose == "invoice" else {}
    for ln in o.lines:
        prod = products.get(ln.product_id) if ln.product_id else None
        storable = prod is not None and prod.type == "storable"
        if purpose == "receipt":
            if not storable:
                continue
            pending = ln.quantity - ln.qty_received
        else:
            limit = ln.qty_received if storable else ln.quantity
            pending = limit - ln.qty_invoiced - drafted.get(ln.id, ZERO)
        out.append(
            PendingLine(
                order_line_id=ln.id,
                product_id=ln.product_id,
                sku=prod.sku if prod else None,
                description=ln.description,
                uom_id=ln.uom_id,
                ordered=ln.quantity,
                received=ln.qty_received,
                invoiced=ln.qty_invoiced,
                pending=max(pending, ZERO),
            )
        )
    return out


# ------------------------------------------------------------------------------ listado
def list_stmt(
    params: ListParams,
    *,
    status: str | None,
    supplier_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    expected_from: date | None,
    expected_to: date | None,
    total_from: Decimal | None,
    total_to: Decimal | None,
) -> Select[Any]:
    stmt = select(PurchaseOrder, Partner.code.label("pcode"), Partner.name.label("pname")).join(
        Partner, Partner.id == PurchaseOrder.partner_id
    )
    if status:
        stmt = stmt.where(PurchaseOrder.status == status)
    if supplier_id:
        stmt = stmt.where(PurchaseOrder.partner_id == supplier_id)
    for col, lo, hi in (
        (PurchaseOrder.order_date, date_from, date_to),
        (PurchaseOrder.expected_date, expected_from, expected_to),
        (PurchaseOrder.amount_total, total_from, total_to),
    ):
        if lo is not None:
            stmt = stmt.where(col >= lo)
        if hi is not None:
            stmt = stmt.where(col <= hi)
    if params.q:
        stmt = stmt.where(or_(ilike_any(params.q, PurchaseOrder.number, Partner.name, Partner.code)))
    return apply_sort(stmt, params, SORTABLE, ["-date", "-number"], PurchaseOrder.id)


def list_items(db: Session, rows: list[Any]) -> list[PurchaseOrderListItem]:
    progress = order_progress(db, [r.PurchaseOrder.id for r in rows])
    whs = {w: warehouse_ref(db, w) for w in {r.PurchaseOrder.warehouse_id for r in rows}}
    out = []
    for r in rows:
        o = r.PurchaseOrder
        rs, ins = progress[o.id]
        out.append(
            PurchaseOrderListItem(
                id=o.id,
                number=o.number,
                status=o.status,
                date=o.order_date,
                partner=PartnerRef(id=o.partner_id, code=r.pcode, name=r.pname),
                total=o.amount_total,
                currency_code=o.currency_code,
                version=o.version,
                warehouse=whs[o.warehouse_id],
                expected_date=o.expected_date,
                receipt_status=rs,
                invoice_status=ins,
            )
        )
    return out
