"""Reservas de stock de pedidos (RF-VEN-004): una activa por linea; disponible = existencias - reservado.

Todo se hace en la transaccion del documento. Los niveles se bloquean en orden de producto (sin interbloqueos).
Las cantidades de reserva estan en la unidad BASE del producto.
"""

import uuid
from collections.abc import Iterable
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from erp.modules.inventory.models import StockLevel
from erp.modules.masterdata.models import Product, Uom
from erp.modules.sales.models import SalesOrder, SalesOrderLine, StockReservation
from erp.shared.commercial import uom_factor
from erp.shared.context import get_ctx
from erp.shared.ids import uuid7

ZERO = Decimal(0)


def lock_level(db: Session, product_id: uuid.UUID, warehouse_id: uuid.UUID) -> StockLevel:
    ctx = get_ctx(db)
    assert ctx is not None and ctx.company_id is not None
    db.execute(
        text(
            "insert into stock_levels (company_id, product_id, warehouse_id) values (:c, :p, :w) "
            "on conflict (company_id, product_id, warehouse_id) do nothing"
        ),
        {"c": ctx.company_id, "p": product_id, "w": warehouse_id},
    )
    return db.execute(
        select(StockLevel)
        .where(StockLevel.product_id == product_id, StockLevel.warehouse_id == warehouse_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()


def active_by_line(db: Session, line_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, StockReservation]:
    ids = list(line_ids)
    if not ids:
        return {}
    rows = db.execute(
        select(StockReservation).where(StockReservation.order_line_id.in_(ids), StockReservation.status == "active")
    ).scalars()
    return {r.order_line_id: r for r in rows}


def factor_of(db: Session, line: SalesOrderLine, product: Product) -> Decimal:
    uoms = {u.id: u for u in db.execute(select(Uom).where(Uom.id.in_([line.uom_id, product.uom_id]))).scalars()}
    return uom_factor(uoms[line.uom_id], uoms[product.uom_id])


def reserve_order(db: Session, order: SalesOrder, products: dict[uuid.UUID, Product]) -> None:
    """Reserva min(pendiente, disponible) por linea almacenable; permite reserva parcial."""
    lines = sorted(
        (ln for ln in order.lines if ln.product_id and products[ln.product_id].type == "storable"),
        key=lambda ln: (str(ln.product_id), ln.line_no),
    )
    res = active_by_line(db, [ln.id for ln in lines])
    for ln in lines:
        assert ln.product_id is not None
        cur = res.get(ln.id)
        pending = (ln.quantity - ln.qty_delivered) * factor_of(db, ln, products[ln.product_id]) - (
            cur.quantity if cur else ZERO
        )
        if pending <= 0:
            continue
        level = lock_level(db, ln.product_id, order.warehouse_id)
        take = min(pending, max(level.qty_on_hand - level.qty_reserved, ZERO))
        if take <= 0:
            continue
        level.qty_reserved += take
        if cur is not None:
            cur.quantity += take
        else:
            db.add(
                StockReservation(
                    id=uuid7(),
                    company_id=order.company_id,
                    order_line_id=ln.id,
                    product_id=ln.product_id,
                    warehouse_id=order.warehouse_id,
                    quantity=take,
                    status="active",
                )
            )
    db.flush()


def release_order(db: Session, order: SalesOrder) -> None:
    res = active_by_line(db, [ln.id for ln in order.lines])
    for r in sorted(res.values(), key=lambda r: str(r.product_id)):
        level = lock_level(db, r.product_id, r.warehouse_id)
        level.qty_reserved -= r.quantity
        r.status = "released"
    db.flush()


def release_line(db: Session, line: SalesOrderLine) -> None:
    """Libera la reserva activa de una linea (devuelve lo reservado al disponible)."""
    r = active_by_line(db, [line.id]).get(line.id)
    if r is None:
        return
    level = lock_level(db, r.product_id, r.warehouse_id)
    level.qty_reserved -= r.quantity
    r.status = "released"
    db.flush()


def consume(db: Session, line: SalesOrderLine, qty_base: Decimal, warehouse_id: uuid.UUID) -> Decimal:
    """Consume reserva al validar un albaran; devuelve lo consumido (puede ser menos que qty_base)."""
    r = active_by_line(db, [line.id]).get(line.id)
    if r is None or r.warehouse_id != warehouse_id:
        return ZERO
    take = min(r.quantity, qty_base)
    level = lock_level(db, r.product_id, r.warehouse_id)
    level.qty_reserved -= take
    r.quantity -= take
    if r.quantity == 0:
        r.status = "consumed"
        r.quantity = take  # una reserva consumida conserva la cantidad consumida
    db.flush()
    return take
