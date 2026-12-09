"""API publica de compras para otros modulos (inventario: 'pendiente de recibir')."""

import uuid
from collections.abc import Iterable
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from erp.modules.purchasing.common import RECEIVABLE_STATES
from erp.modules.purchasing.models import PurchaseOrder, PurchaseOrderLine

ZERO = Decimal(0)


def incoming_by_product_warehouse(
    db: Session, product_ids: Iterable[uuid.UUID], warehouse_id: uuid.UUID | None = None
) -> dict[tuple[uuid.UUID, uuid.UUID], Decimal]:
    """Pendiente de recibir = suma (cantidad - recibida) de lineas de ordenes confirmadas o recibidas parcialmente."""
    ids = list(product_ids)
    if not ids:
        return {}
    q = (
        select(
            PurchaseOrderLine.product_id,
            PurchaseOrder.warehouse_id,
            func.sum(PurchaseOrderLine.quantity - PurchaseOrderLine.qty_received),
        )
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.order_id)
        .where(PurchaseOrder.status.in_(RECEIVABLE_STATES), PurchaseOrderLine.product_id.in_(ids))
        .group_by(PurchaseOrderLine.product_id, PurchaseOrder.warehouse_id)
    )
    if warehouse_id is not None:
        q = q.where(PurchaseOrder.warehouse_id == warehouse_id)
    return {(r[0], r[1]): Decimal(r[2]) for r in db.execute(q).all() if r[0] is not None and r[2] and r[2] > 0}


def incoming_by_product(db: Session, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    out: dict[uuid.UUID, Decimal] = {}
    for (pid, _wh), qty in incoming_by_product_warehouse(db, product_ids).items():
        out[pid] = out.get(pid, ZERO) + qty
    return out
