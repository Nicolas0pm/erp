"""Resolucion de referencias a documentos (RelatedDocRef) por tipo; usada por movimientos y trazabilidad."""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.inventory.models import InventoryAdjustment
from erp.modules.purchasing.models import PurchaseReceipt
from erp.modules.sales.models import SalesDelivery
from erp.shared.commercial import RelatedDocRef


def resolve_refs(
    db: Session, pairs: Iterable[tuple[str, uuid.UUID, date]]
) -> dict[tuple[str, uuid.UUID], RelatedDocRef]:
    """(tipo, id, fecha de respaldo) -> referencia con numero y estado. Tipos aun sin modulo: sin numero."""
    by_type: dict[str, set[uuid.UUID]] = defaultdict(set)
    fallback: dict[tuple[str, uuid.UUID], date] = {}
    for t, i, d in pairs:
        by_type[t].add(i)
        fallback[(t, i)] = d
    out: dict[tuple[str, uuid.UUID], RelatedDocRef] = {}
    if by_type.get("purchase_receipt"):
        for r in db.execute(
            select(PurchaseReceipt).where(PurchaseReceipt.id.in_(by_type["purchase_receipt"]))
        ).scalars():
            out[("purchase_receipt", r.id)] = RelatedDocRef(
                type="purchase_receipt", id=r.id, number=r.number, status=r.status, date=r.receipt_date
            )
    if by_type.get("inventory_adjustment"):
        for a in db.execute(
            select(InventoryAdjustment).where(InventoryAdjustment.id.in_(by_type["inventory_adjustment"]))
        ).scalars():
            out[("inventory_adjustment", a.id)] = RelatedDocRef(
                type="inventory_adjustment", id=a.id, number=a.number, status=a.status, date=a.adjustment_date
            )
    if by_type.get("sales_delivery"):
        for dv in db.execute(select(SalesDelivery).where(SalesDelivery.id.in_(by_type["sales_delivery"]))).scalars():
            out[("sales_delivery", dv.id)] = RelatedDocRef(
                type="sales_delivery", id=dv.id, number=dv.number, status=dv.status, date=dv.delivery_date
            )
    for key, d in fallback.items():
        if key not in out:
            out[key] = RelatedDocRef(type=key[0], id=key[1], number=None, status="validated", date=d)
    return out
