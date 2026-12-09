"""Stock, movimientos, kardex e integridad (RF-INV-003..006, RF-INV-009)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select, text
from sqlalchemy.orm import Session

from erp.modules.documents.refs import resolve_refs
from erp.modules.inventory.models import ProductCost, StockLevel, StockMove, Warehouse
from erp.modules.inventory.schemas import (
    IntegrityOut,
    KardexOpening,
    KardexOut,
    KardexRow,
    StockMismatch,
    StockMoveOut,
    StockRow,
)
from erp.modules.masterdata.models import Product, ProductCategory, Uom
from erp.modules.purchasing.public import incoming_by_product_warehouse
from erp.shared.commercial import ProductRef, WarehouseRef
from erp.shared.context import get_ctx
from erp.shared.dbutil import user_refs
from erp.shared.errors import not_found
from erp.shared.pagination import ListParams, apply_sort, ilike_any, paginate
from erp.shared.security import Principal
from erp.shared.tenancy import tenant_sql

ZERO = Decimal(0)
VIEW_COST = "masterdata.product.view_cost"


# ------------------------------------------------------------------------------ stock
def stock_stmt(
    params: ListParams,
    *,
    product_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None,
    category_id: uuid.UUID | None,
    only_with_stock: bool,
    only_negative: bool,
) -> Select[Any]:
    stmt = (
        select(
            StockLevel,
            Product.sku.label("sku"),
            Product.name.label("pname"),
            Uom.code.label("uom_code"),
            Warehouse.code.label("wcode"),
            Warehouse.name.label("wname"),
            ProductCost.avg_cost.label("avg_cost"),
        )
        .join(Product, Product.id == StockLevel.product_id)
        .join(Uom, Uom.id == Product.uom_id)
        .join(Warehouse, Warehouse.id == StockLevel.warehouse_id)
        .outerjoin(ProductCost, ProductCost.product_id == StockLevel.product_id)
    )
    if product_id:
        stmt = stmt.where(StockLevel.product_id == product_id)
    if warehouse_id:
        stmt = stmt.where(StockLevel.warehouse_id == warehouse_id)
    if category_id:
        sub = select(ProductCategory.path).where(ProductCategory.id == category_id).scalar_subquery()
        stmt = stmt.where(
            Product.category_id.in_(select(ProductCategory.id).where(ProductCategory.path.like(func.concat(sub, "%"))))
        )
    if only_with_stock:
        stmt = stmt.where(StockLevel.qty_on_hand != 0)
    if only_negative:
        stmt = stmt.where(StockLevel.qty_on_hand < 0)
    if params.q:
        stmt = stmt.where(ilike_any(params.q, Product.sku, Product.name))
    allowed = {
        "sku": Product.sku,
        "name": Product.name,
        "warehouse": Warehouse.code,
        "on_hand": StockLevel.qty_on_hand,
        "reserved": StockLevel.qty_reserved,
    }
    return apply_sort(stmt, params, allowed, ["sku", "warehouse"], StockLevel.product_id)


def stock_rows(p: Principal, rows: list[Any]) -> list[StockRow]:
    show_cost = p.has(VIEW_COST)
    incoming = incoming_by_product_warehouse(p.db, {r.StockLevel.product_id for r in rows})
    out = []
    for r in rows:
        lv = r.StockLevel
        inc = incoming.get((lv.product_id, lv.warehouse_id), ZERO)
        cost = r.avg_cost if r.avg_cost is not None else ZERO
        out.append(
            StockRow(
                product=ProductRef(id=lv.product_id, sku=r.sku, name=r.pname, uom_code=r.uom_code),
                warehouse=WarehouseRef(id=lv.warehouse_id, code=r.wcode, name=r.wname),
                on_hand=lv.qty_on_hand,
                reserved=lv.qty_reserved,
                available=lv.qty_on_hand - lv.qty_reserved,
                incoming=inc,
                avg_cost=cost if show_cost else None,
                value=(lv.qty_on_hand * cost).quantize(Decimal("0.0001")) if show_cost else None,
            )
        )
    return out


def list_stock(p: Principal, params: ListParams, **filters: Any) -> tuple[list[StockRow], int]:
    rows, total = paginate(p.db, stock_stmt(params, **filters), params, scalars=False)
    return stock_rows(p, rows), total


# ------------------------------------------------------------------------------ movimientos
def moves_stmt(
    params: ListParams,
    *,
    product_id: uuid.UUID | None,
    warehouse_id: uuid.UUID | None,
    move_type: str | None,
    date_from: date | None,
    date_to: date | None,
    source_type: str | None,
) -> Select[Any]:
    stmt = (
        select(
            StockMove,
            Product.sku.label("sku"),
            Product.name.label("pname"),
            Uom.code.label("uom_code"),
            Warehouse.code.label("wcode"),
            Warehouse.name.label("wname"),
        )
        .join(Product, Product.id == StockMove.product_id)
        .join(Uom, Uom.id == Product.uom_id)
        .join(Warehouse, Warehouse.id == StockMove.warehouse_id)
    )
    if product_id:
        stmt = stmt.where(StockMove.product_id == product_id)
    if warehouse_id:
        stmt = stmt.where(StockMove.warehouse_id == warehouse_id)
    if move_type:
        stmt = stmt.where(StockMove.move_type == move_type)
    if source_type:
        stmt = stmt.where(StockMove.source_type == source_type)
    if date_from:
        stmt = stmt.where(StockMove.move_date >= date_from)
    if date_to:
        stmt = stmt.where(StockMove.move_date <= date_to)
    if params.q:
        stmt = stmt.where(ilike_any(params.q, Product.sku, Product.name))
    allowed = {"date": StockMove.move_date, "seq": StockMove.seq, "quantity": StockMove.quantity, "sku": Product.sku}
    return apply_sort(stmt, params, allowed, ["-date", "-seq"], StockMove.id)


def move_outs(p: Principal, rows: list[Any]) -> list[StockMoveOut]:
    db = p.db
    show_cost = p.has(VIEW_COST)
    refs = resolve_refs(db, {(r.StockMove.source_type, r.StockMove.source_id, r.StockMove.move_date) for r in rows})
    users = user_refs(db, [r.StockMove.created_by for r in rows])
    out = []
    for r in rows:
        m = r.StockMove
        out.append(
            StockMoveOut(
                id=m.id,
                date=m.move_date,
                move_type=m.move_type,
                product=ProductRef(id=m.product_id, sku=r.sku, name=r.pname, uom_code=r.uom_code),
                warehouse=WarehouseRef(id=m.warehouse_id, code=r.wcode, name=r.wname),
                quantity=m.quantity,
                direction=m.direction,
                unit_cost=m.unit_cost if show_cost else None,
                total_value=m.total_value if show_cost else None,
                source=refs[(m.source_type, m.source_id)],
                user=users.get(m.created_by) if m.created_by else None,
                created_at=m.created_at,
            )
        )
    return out


def list_moves(p: Principal, params: ListParams, **filters: Any) -> tuple[list[StockMoveOut], int]:
    rows, total = paginate(p.db, moves_stmt(params, **filters), params, scalars=False)
    return move_outs(p, rows), total


# ------------------------------------------------------------------------------ kardex
def kardex(
    p: Principal,
    product_id: uuid.UUID,
    warehouse_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    page: int,
    page_size: int,
) -> KardexOut:
    """Historial con saldo acumulado: la ventana corre sobre TODO el historico hasta `date_to`, asi cada pagina
    continua el saldo de la anterior; `opening` es el saldo previo a `date_from`."""
    db = p.db
    show_cost = p.has(VIEW_COST)
    prod = db.execute(
        select(Product, Uom.code.label("uom_code")).join(Uom, Uom.id == Product.uom_id).where(Product.id == product_id)
    ).one_or_none()
    if prod is None:
        raise not_found("Producto")
    wh: Warehouse | None = None
    if warehouse_id:
        wh = db.get(Warehouse, warehouse_id)
        if wh is None:
            raise not_found("Almacen")
    base = select(StockMove.id).where(StockMove.product_id == product_id)
    if warehouse_id:
        base = base.where(StockMove.warehouse_id == warehouse_id)
    if date_to:
        base = base.where(StockMove.move_date <= date_to)
    order = (StockMove.move_date, StockMove.seq)
    running = base.add_columns(
        func.sum(StockMove.quantity * StockMove.direction).over(order_by=order).label("bq"),
        func.sum(StockMove.total_value * StockMove.direction).over(order_by=order).label("bv"),
    ).subquery()
    page_ids = (
        select(StockMove, running.c.bq, running.c.bv, Warehouse.code.label("wcode"), Warehouse.name.label("wname"))
        .join(running, running.c.id == StockMove.id)
        .join(Warehouse, Warehouse.id == StockMove.warehouse_id)
    )
    if date_from:
        page_ids = page_ids.where(StockMove.move_date >= date_from)
    total = db.execute(select(func.count()).select_from(page_ids.order_by(None).subquery())).scalar_one()
    rows = db.execute(
        page_ids.order_by(StockMove.move_date, StockMove.seq).limit(page_size).offset((page - 1) * page_size)
    ).all()

    oq, ov = ZERO, ZERO
    if date_from:
        opening_q = select(
            func.coalesce(func.sum(StockMove.quantity * StockMove.direction), 0),
            func.coalesce(func.sum(StockMove.total_value * StockMove.direction), 0),
        ).where(StockMove.product_id == product_id, StockMove.move_date < date_from)
        if warehouse_id:
            opening_q = opening_q.where(StockMove.warehouse_id == warehouse_id)
        oq, ov = db.execute(opening_q).one()

    pref = ProductRef(id=prod.Product.id, sku=prod.Product.sku, name=prod.Product.name, uom_code=prod.uom_code)
    refs = resolve_refs(db, {(r.StockMove.source_type, r.StockMove.source_id, r.StockMove.move_date) for r in rows})
    users = user_refs(db, [r.StockMove.created_by for r in rows])
    out_rows = []
    for r in rows:
        m = r.StockMove
        mv = StockMoveOut(
            id=m.id,
            date=m.move_date,
            move_type=m.move_type,
            product=pref,
            warehouse=WarehouseRef(id=m.warehouse_id, code=r.wcode, name=r.wname),
            quantity=m.quantity,
            direction=m.direction,
            unit_cost=m.unit_cost if show_cost else None,
            total_value=m.total_value if show_cost else None,
            source=refs[(m.source_type, m.source_id)],
            user=users.get(m.created_by) if m.created_by else None,
            created_at=m.created_at,
        )
        out_rows.append(
            KardexRow(
                move=mv,
                qty_in=m.quantity if m.direction > 0 else ZERO,
                qty_out=m.quantity if m.direction < 0 else ZERO,
                balance_qty=r.bq,
                avg_cost_after=m.avg_cost_after if show_cost else None,
                balance_value=r.bv if show_cost else None,
            )
        )
    return KardexOut(
        product=pref,
        warehouse=WarehouseRef(id=wh.id, code=wh.code, name=wh.name) if wh else None,
        opening=KardexOpening(quantity=oq, value=ov if show_cost else None),
        rows=out_rows,
        total=int(total),
        page=page,
        page_size=page_size,
    )


# ------------------------------------------------------------------------------ integridad
def integrity_check(db: Session) -> IntegrityOut:
    ctx = get_ctx(db)
    assert ctx is not None
    rows = db.execute(
        text(
            "select product_id, warehouse_id, level_qty, moves_qty from v_stock_integrity where company_id = :company_id order by product_id, warehouse_id"
        ),
        tenant_sql(ctx.company_id),
    ).all()
    mm = [
        StockMismatch(
            product_id=r.product_id, warehouse_id=r.warehouse_id, level_qty=r.level_qty, moves_qty=r.moves_qty
        )
        for r in rows
    ]
    return IntegrityOut(ok=not mm, mismatches=mm)
