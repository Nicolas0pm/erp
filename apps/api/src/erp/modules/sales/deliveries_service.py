"""Albaranes (RF-VEN-006): draft -> validated | cancelled (solo borrador). Validar saca stock a coste medio y consume reservas."""

import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.inventory import public as inv
from erp.modules.inventory.models import StockLevel, StockMove, Warehouse
from erp.modules.masterdata.models import Partner, Product, Uom
from erp.modules.sales import common as sc
from erp.modules.sales import reservations as rsv
from erp.modules.sales.models import (
    SalesDelivery,
    SalesDeliveryLine,
    SalesInvoice,
    SalesInvoiceLine,
    SalesOrder,
    SalesOrderLine,
)
from erp.modules.sales.orders_service import load_order, refresh_statuses
from erp.modules.sales.schemas import (
    DeliveryIn,
    DeliveryLineIn,
    DeliveryLineOut,
    DeliveryListItem,
    DeliveryOut,
    DeliveryPatch,
)
from erp.shared.clock import utcnow
from erp.shared.commercial import ProductRef, RelatedDocRef, UomRef, WarehouseRef, today, uom_factor
from erp.shared.dbutil import check_version, flush_checked
from erp.shared.docutil import check_same_fiscal_year, load_warehouse, new_number, snapshot_for, stamps, warehouse_ref
from erp.shared.errors import AppError, FieldError, conflict, not_found
from erp.shared.ids import uuid7
from erp.shared.money import quantize
from erp.shared.pagination import ListParams, apply_sort, ilike_any
from erp.shared.schemas import fmt_decimal
from erp.shared.security import Principal

ZERO = Decimal(0)
SORTABLE = {
    "number": SalesDelivery.number,
    "date": SalesDelivery.delivery_date,
    "status": SalesDelivery.status,
    "created_at": SalesDelivery.created_at,
}


def _err(status: int, code: str, i: int, field: str, detail: str) -> AppError:
    return AppError(status, code, detail, errors=[FieldError(field=f"lines[{i}].{field}", code=code)])


def load_delivery(db: Session, did: uuid.UUID) -> SalesDelivery:
    d = db.execute(
        select(SalesDelivery)
        .where(SalesDelivery.id == did)
        .options(selectinload(SalesDelivery.lines))
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if d is None:
        raise not_found("Albaran")
    return d


def delivery_ref(d: SalesDelivery) -> RelatedDocRef:
    return RelatedDocRef(type="sales_delivery", id=d.id, number=d.number, status=d.status, date=d.delivery_date)


def delivery_out(p: Principal, d: SalesDelivery) -> DeliveryOut:
    db = p.db
    order = db.get(SalesOrder, d.order_id)
    assert order is not None
    olines = {
        ln.id: ln for ln in db.execute(select(SalesOrderLine).where(SalesOrderLine.order_id == d.order_id)).scalars()
    }
    pids = [ln.product_id for ln in d.lines]
    products = {x.id: x for x in db.execute(select(Product).where(Product.id.in_(pids))).scalars()}
    uoms = {u.id: u for u in db.execute(select(Uom).where(Uom.id.in_([ln.uom_id for ln in d.lines]))).scalars()}
    uom_codes = {
        x.id: x.code
        for x in db.execute(select(Uom).where(Uom.id.in_({pr.uom_id for pr in products.values()}))).scalars()
    }
    costs: dict[uuid.UUID | None, Decimal] = {}
    if d.status == "validated" and p.has("masterdata.product.view_cost"):
        costs = {
            m.source_line_id: m.unit_cost
            for m in db.execute(
                select(StockMove).where(StockMove.source_type == "sales_delivery", StockMove.source_id == d.id)
            ).scalars()
        }
    from erp.modules.sales.related import related_of

    origin, targets = related_of(db, "sales_delivery", d.id)
    return DeliveryOut(
        id=d.id,
        number=d.number,
        status=d.status,
        date=d.delivery_date,
        order=RelatedDocRef(
            type="sales_order", id=order.id, number=order.number, status=order.status, date=order.order_date
        ),
        partner=snapshot_for(db, order.partner_snapshot, d.partner_id, order.billing_address_id),
        warehouse=warehouse_ref(db, d.warehouse_id),
        notes=d.notes,
        validated_at=d.validated_at,
        lines=[
            DeliveryLineOut(
                id=ln.id,
                order_line_id=ln.order_line_id,
                product=ProductRef(
                    id=ln.product_id,
                    sku=products[ln.product_id].sku,
                    name=products[ln.product_id].name,
                    uom_code=uom_codes[products[ln.product_id].uom_id],
                ),
                description=olines[ln.order_line_id].description,
                quantity=ln.quantity,
                uom=UomRef(id=ln.uom_id, code=uoms[ln.uom_id].code),
                unit_cost=costs.get(ln.id),
            )
            for ln in d.lines
        ],
        related=origin + targets,
        version=d.version,
        **stamps(db, d),
    )


def get_delivery(p: Principal, did: uuid.UUID) -> DeliveryOut:
    return delivery_out(p, load_delivery(p.db, did))


# ------------------------------------------------------------------------------ lineas
def _pending(order: SalesOrder, products: dict[uuid.UUID, Product]) -> dict[uuid.UUID, tuple[SalesOrderLine, Decimal]]:
    return {
        ln.id: (ln, ln.quantity - ln.qty_delivered) for ln in order.lines if sc.is_storable(products, ln.product_id)
    }


def _check_wanted(
    order: SalesOrder, products: dict[uuid.UUID, Product], lines: list[DeliveryLineIn]
) -> list[tuple[uuid.UUID, Decimal]]:
    pend = _pending(order, products)
    by_id = {ln.id for ln in order.lines}
    seen: set[uuid.UUID] = set()
    out: list[tuple[uuid.UUID, Decimal]] = []
    for i, ln in enumerate(lines):
        if ln.order_line_id not in by_id:
            raise _err(422, "INVALID_REFERENCE", i, "order_line_id", "La linea no pertenece al pedido")
        if ln.order_line_id not in pend:
            raise _err(
                422, "SERVICE_LINE_NOT_DELIVERABLE", i, "order_line_id", "La linea no es de un producto almacenable"
            )
        if ln.order_line_id in seen:
            raise _err(422, "DUPLICATE_LINE", i, "order_line_id", "Linea repetida")
        seen.add(ln.order_line_id)
        if ln.quantity > pend[ln.order_line_id][1]:
            raise _err(422, "QUANTITY_EXCEEDS_PENDING", i, "quantity", "La cantidad supera lo pendiente de entregar")
        out.append((ln.order_line_id, ln.quantity))
    return out


def _build_lines(
    db: Session,
    d: SalesDelivery,
    order: SalesOrder,
    wanted: list[tuple[uuid.UUID, Decimal]],
    products: dict[uuid.UUID, Product],
    *,
    start_no: int = 1,
    existing: dict[uuid.UUID, SalesDeliveryLine] | None = None,
) -> None:
    uoms = {u.id: u for u in db.execute(select(Uom)).scalars()}
    olines = {ln.id: ln for ln in order.lines}
    no = start_no
    for ol_id, qty in wanted:
        ol = olines[ol_id]
        assert ol.product_id is not None
        base = quantize(qty * uom_factor(uoms[ol.uom_id], uoms[products[ol.product_id].uom_id]), 6)
        cur = (existing or {}).get(ol_id)
        if cur is not None:
            cur.quantity, cur.quantity_base = qty, base
        else:
            d.lines.append(
                SalesDeliveryLine(
                    id=uuid7(),
                    company_id=d.company_id,
                    line_no=no,
                    order_line_id=ol_id,
                    product_id=ol.product_id,
                    uom_id=ol.uom_id,
                    quantity=qty,
                    quantity_base=base,
                )
            )
            no += 1


# ------------------------------------------------------------------------------ operaciones
def create_delivery(p: Principal, data: DeliveryIn) -> DeliveryOut:
    db = p.db
    order = load_order(db, data.order_id, lock=True)
    if order.status != "confirmed":
        raise conflict("ORDER_NOT_CONFIRMED", "El pedido no esta confirmado")
    wh = load_warehouse(db, data.warehouse_id or order.warehouse_id)
    dt = data.date or today(db)
    products = sc.product_types(db, [ln.product_id for ln in order.lines])
    if data.lines is None:
        wanted = [(lid, pend) for lid, (_, pend) in _pending(order, products).items() if pend > 0]
        if not wanted:
            raise conflict("NOTHING_TO_DELIVER", "No hay nada pendiente de entregar en el pedido")
    else:
        if not data.lines:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "El albaran no tiene lineas",
                errors=[FieldError(field="lines", code="REQUIRED")],
            )
        wanted = _check_wanted(order, products, data.lines)
    num = new_number(db, "sales_delivery", dt)
    d = SalesDelivery(
        id=uuid7(),
        company_id=p.active_company,
        series_id=num.series_id,
        fiscal_year_id=num.fiscal_year_id,
        number_seq=num.number_seq,
        number=num.number,
        order_id=order.id,
        partner_id=order.partner_id,
        warehouse_id=wh.id,
        delivery_date=dt,
        status="draft",
        delivery_address_id=order.delivery_address_id,
        notes=data.notes,
    )
    d.lines = []
    db.add(d)
    flush_checked(db)
    _build_lines(db, d, order, wanted, products)
    flush_checked(db)
    return delivery_out(p, load_delivery(db, d.id))


def update_delivery(p: Principal, did: uuid.UUID, data: DeliveryPatch) -> DeliveryOut:
    db = p.db
    d = load_delivery(db, did)
    check_version(d, data.version)
    if d.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede modificar un albaran en borrador")
    if data.date is not None and data.date != d.delivery_date:
        check_same_fiscal_year(db, d.fiscal_year_id, data.date)
        d.delivery_date = data.date
    if "notes" in data.model_fields_set:
        d.notes = data.notes
    if data.lines is not None:
        if not data.lines:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "El albaran no tiene lineas",
                errors=[FieldError(field="lines", code="REQUIRED")],
            )
        order = load_order(db, d.order_id, lock=True)
        products = sc.product_types(db, [ln.product_id for ln in order.lines])
        wanted = _check_wanted(order, products, data.lines)
        keep = {ol for ol, _ in wanted}
        for ln in [ln for ln in d.lines if ln.order_line_id not in keep]:
            d.lines.remove(ln)
        db.flush()
        existing = {ln.order_line_id: ln for ln in d.lines}
        start = max((ln.line_no for ln in d.lines), default=0) + 1
        _build_lines(db, d, order, wanted, products, start_no=start, existing=existing)
    flush_checked(db)
    return delivery_out(p, load_delivery(db, d.id))


def cancel_delivery(p: Principal, did: uuid.UUID, version: int) -> DeliveryOut:
    d = load_delivery(p.db, did)
    check_version(d, version)
    if d.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Un albaran validado no se anula: se corrige con un ajuste")
    d.status = "cancelled"
    flush_checked(p.db)
    return delivery_out(p, load_delivery(p.db, d.id))


def _check_stock(db: Session, d: SalesDelivery, order: SalesOrder) -> None:
    """INSUFFICIENT_STOCK por linea: existencias - reservado por OTROS pedidos (la reserva propia si cuenta)."""
    wh = db.get(Warehouse, d.warehouse_id)
    if wh is None or wh.allow_negative_stock:
        return
    need: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for ln in d.lines:
        need[ln.product_id] += ln.quantity_base
    levels = {
        lv.product_id: lv
        for lv in db.execute(
            select(StockLevel).where(StockLevel.warehouse_id == d.warehouse_id, StockLevel.product_id.in_(list(need)))
        ).scalars()
    }
    own = rsv.active_by_line(db, [ln.order_line_id for ln in d.lines])
    own_by_product: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for r in own.values():
        if r.warehouse_id == d.warehouse_id:
            own_by_product[r.product_id] += r.quantity
    errors = []
    for i, ln in enumerate(d.lines):
        lv = levels.get(ln.product_id)
        avail = (lv.qty_on_hand - lv.qty_reserved if lv else ZERO) + own_by_product[ln.product_id]
        if need[ln.product_id] > avail:
            errors.append(
                FieldError(
                    field=f"lines[{i}].quantity",
                    code="INSUFFICIENT_STOCK",
                    params={
                        "product_id": str(ln.product_id),
                        "available": fmt_decimal(max(avail, ZERO)),
                        "requested": fmt_decimal(need[ln.product_id]),
                    },
                )
            )
    if errors:
        raise AppError(409, "INSUFFICIENT_STOCK", "No hay existencias suficientes", errors=errors)
    del order


def validate_delivery(p: Principal, did: uuid.UUID, version: int) -> DeliveryOut:
    db = p.db
    d = load_delivery(db, did)
    check_version(d, version)
    if d.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede validar un albaran en borrador")
    order = load_order(db, d.order_id, lock=True)
    if order.status != "confirmed":
        raise conflict("ORDER_NOT_CONFIRMED", "El pedido no esta confirmado")
    olines = {ln.id: ln for ln in order.lines}
    asked: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for i, dl in enumerate(d.lines):
        asked[dl.order_line_id] += dl.quantity
        ol = olines[dl.order_line_id]
        if asked[dl.order_line_id] > ol.quantity - ol.qty_delivered:
            raise _err(422, "QUANTITY_EXCEEDS_PENDING", i, "quantity", "La cantidad supera lo pendiente de entregar")
    _check_stock(db, d, order)
    specs = [
        inv.MoveSpec(
            product_id=dl.product_id,
            warehouse_id=d.warehouse_id,
            move_type="sale_out",
            quantity=dl.quantity_base,
            unit_cost=None,
            move_date=d.delivery_date,
            source_type="sales_delivery",
            source_id=d.id,
            source_line_id=dl.id,
            field=f"lines[{i}].quantity",
        )
        for i, dl in enumerate(d.lines)
    ]
    inv.record_moves(db, specs)
    for dl in sorted(d.lines, key=lambda x: str(x.product_id)):
        rsv.consume(db, olines[dl.order_line_id], dl.quantity_base, d.warehouse_id)
        olines[dl.order_line_id].qty_delivered += dl.quantity
    # R3: la reserva que no se ha podido consumir (otro almacen) o que ya no hace falta (linea entregada del todo)
    # se libera; si no, quedaria reservado stock para siempre.
    for ol_id in dict.fromkeys(dl.order_line_id for dl in d.lines):
        ol = olines[ol_id]
        cur = rsv.active_by_line(db, [ol.id]).get(ol.id)
        if cur is not None and (cur.warehouse_id != d.warehouse_id or ol.qty_delivered >= ol.quantity):
            rsv.release_line(db, ol)
    d.status = "validated"
    d.validated_at = utcnow()
    d.validated_by = p.user.id
    refresh_statuses(db, order)
    flush_checked(db)
    return delivery_out(p, load_delivery(db, d.id))


# ------------------------------------------------------------------------------ listado
def list_stmt(
    params: ListParams,
    *,
    status: str | None,
    customer_id: uuid.UUID | None,
    order_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    uninvoiced_only: bool,
) -> Select[Any]:
    stmt = (
        select(SalesDelivery, Partner.name.label("pname"), SalesOrder.number.label("onumber"))
        .join(Partner, Partner.id == SalesDelivery.partner_id)
        .join(SalesOrder, SalesOrder.id == SalesDelivery.order_id)
    )
    for col, val in (
        (SalesDelivery.status, status),
        (SalesDelivery.partner_id, customer_id),
        (SalesDelivery.order_id, order_id),
        (SalesDelivery.warehouse_id, warehouse_id),
    ):
        if val:
            stmt = stmt.where(col == val)
    if date_from:
        stmt = stmt.where(SalesDelivery.delivery_date >= date_from)
    if date_to:
        stmt = stmt.where(SalesDelivery.delivery_date <= date_to)
    if uninvoiced_only:
        from sqlalchemy import exists, func

        billed = (
            select(func.coalesce(func.sum(SalesInvoiceLine.quantity), 0))
            .join(SalesInvoice, SalesInvoice.id == SalesInvoiceLine.invoice_id)
            .where(SalesInvoiceLine.delivery_line_id == SalesDeliveryLine.id, SalesInvoice.invoice_type == "invoice")
            .scalar_subquery()
        )
        stmt = stmt.where(
            SalesDelivery.status == "validated",
            exists().where(SalesDeliveryLine.delivery_id == SalesDelivery.id, SalesDeliveryLine.quantity > billed),
        )
    if params.q:
        stmt = stmt.where(ilike_any(params.q, SalesDelivery.number, Partner.name, SalesOrder.number))
    return apply_sort(stmt, params, SORTABLE, ["-date", "-number"], SalesDelivery.id)


def list_items(db: Session, rows: list[Any]) -> list[DeliveryListItem]:
    whs: dict[uuid.UUID, WarehouseRef] = {w: warehouse_ref(db, w) for w in {r.SalesDelivery.warehouse_id for r in rows}}
    return [
        DeliveryListItem(
            id=d.id,
            number=d.number,
            status=d.status,
            date=d.delivery_date,
            order_id=d.order_id,
            order_number=r.onumber,
            partner_id=d.partner_id,
            partner_name=r.pname,
            warehouse=whs[d.warehouse_id],
            version=d.version,
        )
        for r in rows
        for d in [r.SalesDelivery]
    ]
