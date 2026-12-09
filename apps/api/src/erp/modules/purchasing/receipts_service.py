"""Recepciones de mercancia (RF-COM-005): borrador -> validada | anulada (solo borrador). Validar mueve stock."""

import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, exists, func, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.inventory import public as inv
from erp.modules.masterdata.models import Partner, Product, Uom
from erp.modules.purchasing import related as rel
from erp.modules.purchasing.common import (
    RECEIVABLE_STATES,
    check_same_fiscal_year,
    load_warehouse,
    new_number,
    snapshot_for,
    stamps,
    warehouse_ref,
)
from erp.modules.purchasing.models import (
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReceipt,
    PurchaseReceiptLine,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from erp.modules.purchasing.orders_service import load_order, refresh_status
from erp.modules.purchasing.schemas import (
    ReceiptIn,
    ReceiptLineIn,
    ReceiptLineOut,
    ReceiptListItem,
    ReceiptOut,
    ReceiptPatch,
    ReceiptProductRef,
    UomRef,
)
from erp.shared.clock import utcnow
from erp.shared.commercial import PartnerRef, today, uom_factor
from erp.shared.dbutil import check_version, flush_checked
from erp.shared.errors import AppError, FieldError, conflict, not_found
from erp.shared.ids import uuid7
from erp.shared.money import TaxRef, net_unit_price, quantize
from erp.shared.pagination import ListParams, apply_sort, ilike_any
from erp.shared.security import Principal

ZERO = Decimal(0)
SORTABLE = {
    "number": PurchaseReceipt.number,
    "date": PurchaseReceipt.receipt_date,
    "status": PurchaseReceipt.status,
    "created_at": PurchaseReceipt.created_at,
}


def _err(status: int, code: str, i: int, field: str, detail: str) -> AppError:
    return AppError(status, code, detail, errors=[FieldError(field=f"lines[{i}].{field}", code=code)])


def load_receipt(db: Session, rid: uuid.UUID) -> PurchaseReceipt:
    r = db.execute(
        select(PurchaseReceipt)
        .where(PurchaseReceipt.id == rid)
        .options(selectinload(PurchaseReceipt.lines))
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if r is None:
        raise not_found("Recepcion")
    return r


def receipt_out(db: Session, r: PurchaseReceipt) -> ReceiptOut:
    order = db.get(PurchaseOrder, r.order_id)
    partner = db.get(Partner, r.partner_id)
    assert order is not None and partner is not None
    olines = {
        ln.id: ln
        for ln in db.execute(select(PurchaseOrderLine).where(PurchaseOrderLine.order_id == r.order_id)).scalars()
    }
    products = {
        p.id: p for p in db.execute(select(Product).where(Product.id.in_([ln.product_id for ln in r.lines]))).scalars()
    }
    uoms = {u.id: u for u in db.execute(select(Uom).where(Uom.id.in_([ln.uom_id for ln in r.lines]))).scalars()}
    origin, targets = rel.related_of(db, "purchase_receipt", r.id)
    return ReceiptOut(
        id=r.id,
        number=r.number,
        status=r.status,
        date=r.receipt_date,
        order=rel.order_ref(order),
        partner=snapshot_for(db, order.partner_snapshot, partner.id, order.billing_address_id),
        warehouse=warehouse_ref(db, r.warehouse_id),
        supplier_delivery_note=r.supplier_delivery_note,
        notes=r.notes,
        validated_at=r.validated_at,
        lines=[
            ReceiptLineOut(
                id=ln.id,
                order_line_id=ln.order_line_id,
                product=ReceiptProductRef(
                    id=ln.product_id, sku=products[ln.product_id].sku, name=products[ln.product_id].name
                ),
                description=olines[ln.order_line_id].description,
                quantity=ln.quantity,
                uom=UomRef(id=ln.uom_id, code=uoms[ln.uom_id].code),
                unit_cost=ln.unit_cost,
            )
            for ln in r.lines
        ],
        related=origin + targets,
        version=r.version,
        **stamps(db, r),
    )


def get_receipt(db: Session, rid: uuid.UUID) -> ReceiptOut:
    return receipt_out(db, load_receipt(db, rid))


# ------------------------------------------------------------------------------ lineas
def _pending(
    order: PurchaseOrder, products: dict[uuid.UUID, Product]
) -> dict[uuid.UUID, tuple[PurchaseOrderLine, Decimal]]:
    out = {}
    for ln in order.lines:
        prod = products.get(ln.product_id) if ln.product_id else None
        if prod is not None and prod.type == "storable":
            out[ln.id] = (ln, ln.quantity - ln.qty_received)
    return out


def _order_products(db: Session, order: PurchaseOrder) -> dict[uuid.UUID, Product]:
    ids = {ln.product_id for ln in order.lines if ln.product_id}
    return {p.id: p for p in db.execute(select(Product).where(Product.id.in_(ids))).scalars()} if ids else {}


def _unit_cost(
    db: Session, order: PurchaseOrder, ln: PurchaseOrderLine, prod: Product, uoms: dict[uuid.UUID, Uom]
) -> tuple[Decimal, Decimal]:
    """(factor a unidad base, coste unitario neto en unidad y moneda base; 6 decimales)."""
    factor = uom_factor(uoms[ln.uom_id], uoms[prod.uom_id])
    taxes = [TaxRef(t.tax_id, t.tax_name, t.tax_rate) for t in ln.taxes]
    net = net_unit_price(ln.unit_price, ln.discount_pct, taxes, order.prices_include_tax) * order.exchange_rate
    return factor, quantize(net / factor, 6)


def _build_lines(
    db: Session,
    receipt: PurchaseReceipt,
    order: PurchaseOrder,
    wanted: list[tuple[uuid.UUID, Decimal]],
    products: dict[uuid.UUID, Product],
    *,
    start_no: int = 1,
    existing: dict[uuid.UUID, PurchaseReceiptLine] | None = None,
) -> None:
    uoms = {u.id: u for u in db.execute(select(Uom)).scalars()}
    olines = {ln.id: ln for ln in order.lines}
    no = start_no
    for ol_id, qty in wanted:
        ol = olines[ol_id]
        prod = products[ol.product_id]  # type: ignore[index]
        factor, cost = _unit_cost(db, order, ol, prod, uoms)
        base_qty = quantize(qty * factor, 6)
        current = (existing or {}).get(ol_id)
        if current is not None:
            current.quantity, current.quantity_base, current.unit_cost = qty, base_qty, cost
        else:
            receipt.lines.append(
                PurchaseReceiptLine(
                    id=uuid7(),
                    company_id=receipt.company_id,
                    line_no=no,
                    order_line_id=ol_id,
                    product_id=prod.id,
                    uom_id=ol.uom_id,
                    quantity=qty,
                    quantity_base=base_qty,
                    unit_cost=cost,
                )
            )
            no += 1


def _check_wanted(
    order: PurchaseOrder, products: dict[uuid.UUID, Product], lines: list[ReceiptLineIn]
) -> list[tuple[uuid.UUID, Decimal]]:
    pend = _pending(order, products)
    seen: set[uuid.UUID] = set()
    out: list[tuple[uuid.UUID, Decimal]] = []
    for i, ln in enumerate(lines):
        if ln.order_line_id not in pend:
            raise _err(422, "ORDER_LINE_NOT_RECEIVABLE", i, "order_line_id", "La linea no existe o no es almacenable")
        if ln.order_line_id in seen:
            raise _err(422, "DUPLICATE_LINE", i, "order_line_id", "Linea repetida")
        seen.add(ln.order_line_id)
        if ln.quantity > pend[ln.order_line_id][1]:
            raise _err(422, "QUANTITY_EXCEEDS_PENDING", i, "quantity", "La cantidad supera lo pendiente de recibir")
        out.append((ln.order_line_id, ln.quantity))
    return out


# ------------------------------------------------------------------------------ operaciones
def create_receipt(p: Principal, data: ReceiptIn) -> ReceiptOut:
    db = p.db
    order = load_order(db, data.order_id, lock=True)
    if order.status not in RECEIVABLE_STATES:
        raise conflict("ORDER_NOT_CONFIRMED", "La orden no esta confirmada o ya esta recibida")
    wh = load_warehouse(db, data.warehouse_id or order.warehouse_id)
    d = data.date or today(db)
    products = _order_products(db, order)
    if data.lines is None:
        wanted = [(lid, pend) for lid, (_, pend) in _pending(order, products).items() if pend > 0]
        if not wanted:
            raise conflict("NOTHING_TO_RECEIVE", "No hay nada pendiente de recibir en la orden")
    else:
        if not data.lines:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "La recepcion no tiene lineas",
                errors=[FieldError(field="lines", code="REQUIRED")],
            )
        wanted = _check_wanted(order, products, data.lines)
    num = new_number(db, "purchase_receipt", d)
    r = PurchaseReceipt(
        id=uuid7(),
        company_id=p.active_company,
        series_id=num.series_id,
        fiscal_year_id=num.fiscal_year_id,
        number_seq=num.number_seq,
        number=num.number,
        order_id=order.id,
        partner_id=order.partner_id,
        warehouse_id=wh.id,
        receipt_date=d,
        supplier_delivery_note=data.supplier_delivery_note,
        status="draft",
        notes=data.notes,
    )
    r.lines = []
    db.add(r)
    flush_checked(db)
    _build_lines(db, r, order, wanted, products)
    flush_checked(db)
    return receipt_out(db, load_receipt(db, r.id))


def update_receipt(p: Principal, rid: uuid.UUID, data: ReceiptPatch) -> ReceiptOut:
    db = p.db
    r = load_receipt(db, rid)
    check_version(r, data.version)
    if r.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede modificar una recepcion en borrador")
    sent = data.model_fields_set
    if data.date is not None and data.date != r.receipt_date:
        check_same_fiscal_year(db, r.fiscal_year_id, data.date)
        r.receipt_date = data.date
    for f in ("supplier_delivery_note", "notes"):
        if f in sent:
            setattr(r, f, getattr(data, f))
    if data.lines is not None:
        if not data.lines:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "La recepcion no tiene lineas",
                errors=[FieldError(field="lines", code="REQUIRED")],
            )
        order = load_order(db, r.order_id, lock=True)
        products = _order_products(db, order)
        wanted = _check_wanted(order, products, data.lines)
        keep = {ol for ol, _ in wanted}
        for ln in [ln for ln in r.lines if ln.order_line_id not in keep]:
            r.lines.remove(ln)
        db.flush()
        existing = {ln.order_line_id: ln for ln in r.lines}
        start = max((ln.line_no for ln in r.lines), default=0) + 1
        _build_lines(db, r, order, wanted, products, start_no=start, existing=existing)
    flush_checked(db)
    return receipt_out(db, load_receipt(db, r.id))


def cancel_receipt(p: Principal, rid: uuid.UUID, version: int) -> ReceiptOut:
    db = p.db
    r = load_receipt(db, rid)
    check_version(r, version)
    if r.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Una recepcion validada no se anula: se corrige con un ajuste")
    r.status = "cancelled"
    flush_checked(db)
    return receipt_out(db, load_receipt(db, r.id))


def validate_receipt(p: Principal, rid: uuid.UUID, version: int) -> ReceiptOut:
    db = p.db
    r = load_receipt(db, rid)
    check_version(r, version)
    if r.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede validar una recepcion en borrador")
    order = load_order(db, r.order_id, lock=True)  # serializa validaciones concurrentes de la misma orden
    if order.status not in RECEIVABLE_STATES:
        raise conflict("ORDER_NOT_CONFIRMED", "La orden no esta confirmada o ya esta recibida")
    olines = {ln.id: ln for ln in order.lines}
    asked: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for i, rl in enumerate(r.lines):
        asked[rl.order_line_id] += rl.quantity
        ol = olines[rl.order_line_id]
        if asked[rl.order_line_id] > ol.quantity - ol.qty_received:
            raise _err(422, "QUANTITY_EXCEEDS_PENDING", i, "quantity", "La cantidad supera lo pendiente de recibir")
    specs = [
        inv.MoveSpec(
            product_id=rl.product_id,
            warehouse_id=r.warehouse_id,
            move_type="purchase_in",
            quantity=rl.quantity_base,
            unit_cost=rl.unit_cost,
            move_date=r.receipt_date,
            source_type="purchase_receipt",
            source_id=r.id,
            source_line_id=rl.id,
            field=f"lines[{i}].quantity",
        )
        for i, rl in enumerate(r.lines)
    ]
    inv.record_moves(db, specs)
    for rl in r.lines:
        olines[rl.order_line_id].qty_received += rl.quantity
    r.status = "validated"
    r.validated_at = utcnow()
    r.validated_by = p.user.id
    refresh_status(db, order)
    flush_checked(db)
    return receipt_out(db, load_receipt(db, r.id))


# ------------------------------------------------------------------------------ listado
def list_stmt(
    params: ListParams,
    *,
    status: str | None,
    supplier_id: uuid.UUID | None,
    order_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    uninvoiced_only: bool,
) -> Select[Any]:
    stmt = (
        select(
            PurchaseReceipt,
            Partner.code.label("pcode"),
            Partner.name.label("pname"),
            PurchaseOrder.number.label("onumber"),
        )
        .join(Partner, Partner.id == PurchaseReceipt.partner_id)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseReceipt.order_id)
    )
    if status:
        stmt = stmt.where(PurchaseReceipt.status == status)
    if supplier_id:
        stmt = stmt.where(PurchaseReceipt.partner_id == supplier_id)
    if order_id:
        stmt = stmt.where(PurchaseReceipt.order_id == order_id)
    if warehouse_id:
        stmt = stmt.where(PurchaseReceipt.warehouse_id == warehouse_id)
    if date_from:
        stmt = stmt.where(PurchaseReceipt.receipt_date >= date_from)
    if date_to:
        stmt = stmt.where(PurchaseReceipt.receipt_date <= date_to)
    if uninvoiced_only:
        invoiced = (
            select(func.coalesce(func.sum(SupplierInvoiceLine.quantity), 0))
            .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.invoice_id)
            .where(SupplierInvoiceLine.receipt_line_id == PurchaseReceiptLine.id, SupplierInvoice.status != "cancelled")
            .scalar_subquery()
        )
        stmt = stmt.where(
            PurchaseReceipt.status == "validated",
            exists().where(
                PurchaseReceiptLine.receipt_id == PurchaseReceipt.id, PurchaseReceiptLine.quantity > invoiced
            ),
        )
    if params.q:
        stmt = stmt.where(
            ilike_any(
                params.q,
                PurchaseReceipt.number,
                Partner.name,
                Partner.code,
                PurchaseReceipt.supplier_delivery_note,
                PurchaseOrder.number,
            )
        )
    return apply_sort(stmt, params, SORTABLE, ["-date", "-number"], PurchaseReceipt.id)


def list_items(db: Session, rows: list[Any]) -> list[ReceiptListItem]:
    whs = {w: warehouse_ref(db, w) for w in {r.PurchaseReceipt.warehouse_id for r in rows}}
    return [
        ReceiptListItem(
            id=r.PurchaseReceipt.id,
            number=r.PurchaseReceipt.number,
            status=r.PurchaseReceipt.status,
            date=r.PurchaseReceipt.receipt_date,
            order_id=r.PurchaseReceipt.order_id,
            order_number=r.onumber,
            partner=PartnerRef(id=r.PurchaseReceipt.partner_id, code=r.pcode, name=r.pname),
            warehouse=whs[r.PurchaseReceipt.warehouse_id],
            supplier_delivery_note=r.PurchaseReceipt.supplier_delivery_note,
            version=r.PurchaseReceipt.version,
        )
        for r in rows
    ]
