"""API publica de inventario para otros modulos (compras, ventas): unica via para mover stock.

Los movimientos nunca se crean directamente: `record_move` invoca `fn_record_stock_move` (db/schema.sql), que en una
sola transaccion bloquea coste y saldo (orden por producto), calcula el coste medio ponderado, inserta el movimiento
inmutable y actualiza el saldo. El trigger `fn_check_stock_level` rechaza el negativo (`ERP03` -> 409 INSUFFICIENT_STOCK)
salvo almacen con `allow_negative_stock`. Cada movimiento emite `StockMoveRecorded` (misma transaccion).
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from erp.modules.core.models import Company
from erp.modules.inventory.models import ProductCost, StockLevel, StockMove, Warehouse
from erp.modules.masterdata.models import Product
from erp.shared.commercial import RelatedDocRef
from erp.shared.context import get_ctx
from erp.shared.errors import AppError, FieldError
from erp.shared.events import emit
from erp.shared.schemas import fmt_decimal

ZERO = Decimal(0)
MOVE_IN = frozenset({"purchase_in", "adjustment_in", "transfer_in", "customer_return_in"})


@dataclass(frozen=True)
class MoveSpec:
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    move_type: str
    quantity: Decimal
    unit_cost: Decimal | None
    move_date: date
    source_type: str
    source_id: uuid.UUID
    source_line_id: uuid.UUID | None = None
    reversed_move_id: uuid.UUID | None = None
    field: str | None = None  # campo del formulario para el error por linea (p. ej. "lines[0].quantity_delta")


@dataclass(frozen=True)
class StockTotals:
    on_hand: Decimal
    reserved: Decimal
    incoming: Decimal

    @property
    def available(self) -> Decimal:
        return self.on_hand - self.reserved


def _sqlstate(exc: DBAPIError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


def base_currency(db: Session, company_id: uuid.UUID) -> str:
    cache: dict[uuid.UUID, str] = db.info.setdefault("_base_currency", {})
    if company_id not in cache:
        cache[company_id] = db.execute(select(Company.base_currency_code).where(Company.id == company_id)).scalar_one()
    return cache[company_id]


def check_availability(db: Session, warehouse_id: uuid.UUID, needs: Sequence[MoveSpec]) -> None:
    """Valida salidas antes de escribir: 409 INSUFFICIENT_STOCK con `errors[]` por linea (RF-INV-012)."""
    outs = [n for n in needs if n.move_type not in MOVE_IN]
    if not outs:
        return
    wh = db.get(Warehouse, warehouse_id)
    if wh is None or wh.allow_negative_stock:
        return
    need_by_product: dict[uuid.UUID, Decimal] = {}
    for n in outs:
        need_by_product[n.product_id] = need_by_product.get(n.product_id, ZERO) + n.quantity
    have = {
        r.product_id: r.qty_on_hand
        for r in db.execute(
            select(StockLevel.product_id, StockLevel.qty_on_hand).where(
                StockLevel.warehouse_id == warehouse_id, StockLevel.product_id.in_(list(need_by_product))
            )
        )
    }
    errors: list[FieldError] = []
    for n in outs:
        available = have.get(n.product_id, ZERO)
        if available < need_by_product[n.product_id]:
            errors.append(
                FieldError(
                    field=n.field or "quantity",
                    code="INSUFFICIENT_STOCK",
                    params={
                        "product_id": str(n.product_id),
                        "available": fmt_decimal(available),
                        "requested": fmt_decimal(need_by_product[n.product_id]),
                    },
                )
            )
    if errors:
        raise AppError(409, "INSUFFICIENT_STOCK", "No hay existencias suficientes", errors=errors)


def record_move(db: Session, spec: MoveSpec) -> StockMove:
    ctx = get_ctx(db)
    if ctx is None or ctx.company_id is None:
        raise RuntimeError("record_move requiere empresa activa")
    params: dict[str, Any] = {
        "c": ctx.company_id,
        "p": spec.product_id,
        "w": spec.warehouse_id,
        "t": spec.move_type,
        "q": spec.quantity,
        "uc": spec.unit_cost,
        "d": spec.move_date,
        "st": spec.source_type,
        "sid": spec.source_id,
        "slid": spec.source_line_id,
        "u": ctx.user_id,
        "rev": spec.reversed_move_id,
    }
    try:
        with db.begin_nested():
            move_id = db.execute(
                text(
                    "select fn_record_stock_move(cast(:c as uuid), cast(:p as uuid), cast(:w as uuid), :t, "
                    "cast(:q as numeric), cast(:uc as numeric), cast(:d as date), :st, cast(:sid as uuid), "
                    "cast(:slid as uuid), cast(:u as uuid), cast(:rev as uuid))"
                ),
                params,
            ).scalar_one()
    except DBAPIError as exc:
        state = _sqlstate(exc)
        if state == "ERP03":
            f = [
                FieldError(
                    field=spec.field or "quantity",
                    code="INSUFFICIENT_STOCK",
                    params={"product_id": str(spec.product_id)},
                )
            ]
            raise AppError(409, "INSUFFICIENT_STOCK", "No hay existencias suficientes", errors=f) from exc
        if state == "ERP30":
            f = [FieldError(field=spec.field or "quantity", code="MUST_BE_GREATER", params={"gt": "0"})]
            raise AppError(422, "VALIDATION_ERROR", "La cantidad del movimiento debe ser positiva", errors=f) from exc
        if state in ("ERP31", "23503"):  # producto o almacen inexistente (la FK salta antes que el chequeo)
            f = [FieldError(field=spec.field or "product_id", code="INVALID_REFERENCE")]
            raise AppError(422, "VALIDATION_ERROR", "El producto no existe en la empresa", errors=f) from exc
        if state == "ERP32":
            f = [FieldError(field=spec.field or "product_id", code="PRODUCT_NOT_STORABLE")]
            raise AppError(422, "VALIDATION_ERROR", "El producto no es almacenable", errors=f) from exc
        raise
    move = db.execute(select(StockMove).where(StockMove.id == move_id)).scalar_one()
    _emit_move(db, move)
    return move


def record_moves(db: Session, specs: Iterable[MoveSpec]) -> list[StockMove]:
    """Registra varios movimientos en orden estable de producto (evita interbloqueos entre transacciones)."""
    ordered = sorted(specs, key=lambda s: (str(s.product_id), str(s.warehouse_id)))
    keep = _preload(db, ordered)  # referencias vivas: el mapa de identidad de SQLAlchemy es debil
    out = [record_move(db, s) for s in ordered]
    del keep
    return out


def _preload(db: Session, specs: Sequence[MoveSpec]) -> list[Any]:
    """Carga de una vez los productos y almacenes del lote: `db.get` en `_emit_move` sale del mapa de identidad."""
    pids = {s.product_id for s in specs}
    wids = {s.warehouse_id for s in specs}
    rows: list[Any] = []
    if pids:
        rows += db.execute(select(Product).where(Product.id.in_(pids))).scalars().all()
    if wids:
        rows += db.execute(select(Warehouse).where(Warehouse.id.in_(wids))).scalars().all()
    return rows


def _emit_move(db: Session, m: StockMove) -> None:
    product = db.get(Product, m.product_id)
    wh = db.get(Warehouse, m.warehouse_id)
    assert product is not None and wh is not None
    emit(
        db,
        "StockMoveRecorded",
        "stock_move",
        m.id,
        {
            "move_id": m.id,
            "move_type": m.move_type,
            "direction": m.direction,
            "date": m.move_date,
            "currency_code": base_currency(db, m.company_id),
            "product": {"id": product.id, "sku": product.sku, "name": product.name, "category_id": product.category_id},
            "warehouse": {"id": wh.id, "code": wh.code},
            "quantity": m.quantity,
            "unit_cost": m.unit_cost,
            "total_value": m.total_value,
            "avg_cost_after": m.avg_cost_after,
            "source": {"type": m.source_type, "id": m.source_id, "line_id": m.source_line_id},
        },
    )


# -------------------------------------------------------------------------- operaciones con nombre
def receive_stock(db: Session, spec: MoveSpec) -> StockMove:
    """Entrada por compra al coste indicado (moneda base, unidad base)."""
    assert spec.move_type == "purchase_in"
    return record_move(db, spec)


def issue_stock(db: Session, spec: MoveSpec) -> StockMove:
    """Salida valorada al coste medio vigente (el unit_cost del spec se ignora)."""
    assert spec.move_type == "sale_out"
    return record_move(db, spec)


def adjust_stock(db: Session, spec: MoveSpec) -> StockMove:
    assert spec.move_type in ("adjustment_in", "adjustment_out")
    return record_move(db, spec)


# -------------------------------------------------------------------------- consultas
def avg_costs(db: Session, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    ids = list(product_ids)
    if not ids:
        return {}
    rows = db.execute(select(ProductCost.product_id, ProductCost.avg_cost).where(ProductCost.product_id.in_(ids)))
    return {r.product_id: r.avg_cost for r in rows}


def company_qty_total(db: Session, product_id: uuid.UUID) -> Decimal:
    v = db.execute(select(ProductCost.qty_total).where(ProductCost.product_id == product_id)).scalar_one_or_none()
    return v if v is not None else ZERO


def stock_totals(db: Session, product_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, StockTotals]:
    """Existencias, reservado y pendiente de recibir (suma de almacenes) por producto."""
    from erp.modules.purchasing.public import incoming_by_product

    ids = list(product_ids)
    if not ids:
        return {}
    rows = db.execute(
        select(
            StockLevel.product_id,
            func.coalesce(func.sum(StockLevel.qty_on_hand), 0).label("oh"),
            func.coalesce(func.sum(StockLevel.qty_reserved), 0).label("rs"),
        )
        .where(StockLevel.product_id.in_(ids))
        .group_by(StockLevel.product_id)
    ).all()
    levels = {r.product_id: (Decimal(r.oh), Decimal(r.rs)) for r in rows}
    incoming = incoming_by_product(db, ids)
    return {
        pid: StockTotals(levels.get(pid, (ZERO, ZERO))[0], levels.get(pid, (ZERO, ZERO))[1], incoming.get(pid, ZERO))
        for pid in ids
    }


def move_refs(db: Session, source_type: str, source_id: uuid.UUID) -> list[RelatedDocRef]:
    rows = db.execute(
        select(StockMove)
        .where(StockMove.source_type == source_type, StockMove.source_id == source_id)
        .order_by(StockMove.seq)
    ).scalars()
    return [RelatedDocRef(type="stock_move", id=m.id, number=None, status="recorded", date=m.move_date) for m in rows]


def has_stock(db: Session, warehouse_id: uuid.UUID) -> bool:
    return (
        db.execute(
            select(StockLevel.product_id)
            .where(
                StockLevel.warehouse_id == warehouse_id, (StockLevel.qty_on_hand != 0) | (StockLevel.qty_reserved != 0)
            )
            .limit(1)
        ).first()
        is not None
    )


def has_moves(db: Session, product_id: uuid.UUID) -> bool:
    return db.execute(select(StockMove.id).where(StockMove.product_id == product_id).limit(1)).first() is not None


__all__ = [
    "MoveSpec",
    "StockTotals",
    "adjust_stock",
    "avg_costs",
    "check_availability",
    "company_qty_total",
    "has_moves",
    "has_stock",
    "issue_stock",
    "move_refs",
    "receive_stock",
    "record_move",
    "record_moves",
    "stock_totals",
]
