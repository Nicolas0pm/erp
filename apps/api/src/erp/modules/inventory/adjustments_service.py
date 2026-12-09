"""Ajustes de inventario (RF-INV-007): borrador -> confirmado (aprobado y aplicado, permiso `approve`) | cancelado.

Confirmar crea los movimientos `adjustment_in/out` y emite `InventoryAdjustmentConfirmed`. Un ajuste confirmado no se
edita ni se anula: se corrige con otro ajuste (los movimientos son inmutables).
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.inventory import public as inv
from erp.modules.inventory.models import InventoryAdjustment, InventoryAdjustmentLine, Warehouse
from erp.modules.inventory.schemas import (
    AdjustmentIn,
    AdjustmentLineIn,
    AdjustmentLineOut,
    AdjustmentListItem,
    AdjustmentOut,
    AdjustmentPatch,
)
from erp.modules.masterdata.models import Product, Uom
from erp.shared.clock import utcnow
from erp.shared.commercial import ProductRef, WarehouseRef, today
from erp.shared.dbutil import check_version, flush_checked, user_refs
from erp.shared.errors import AppError, FieldError, conflict, not_found, unprocessable
from erp.shared.events import emit
from erp.shared.ids import uuid7
from erp.shared.numbering import next_document_number
from erp.shared.pagination import ListParams, apply_sort, ilike_any
from erp.shared.security import Principal

ZERO = Decimal(0)
SORTABLE = {
    "number": InventoryAdjustment.number,
    "date": InventoryAdjustment.adjustment_date,
    "status": InventoryAdjustment.status,
    "created_at": InventoryAdjustment.created_at,
}


def _err(status: int, code: str, field: str, detail: str) -> AppError:
    return AppError(status, code, detail, errors=[FieldError(field=field, code=code)])


def load_adjustment(db: Session, aid: uuid.UUID) -> InventoryAdjustment:
    a = db.execute(
        select(InventoryAdjustment)
        .where(InventoryAdjustment.id == aid)
        .options(selectinload(InventoryAdjustment.lines))
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if a is None:
        raise not_found("Ajuste")
    return a


def adjustment_out(db: Session, a: InventoryAdjustment) -> AdjustmentOut:
    wh = db.get(Warehouse, a.warehouse_id)
    assert wh is not None
    prods = {
        r.Product.id: (r.Product, r.code)
        for r in db.execute(
            select(Product, Uom.code)
            .join(Uom, Uom.id == Product.uom_id)
            .where(Product.id.in_([ln.product_id for ln in a.lines]))
        ).all()
    }
    refs = user_refs(db, [a.created_by, a.updated_by, a.confirmed_by])
    return AdjustmentOut(
        id=a.id,
        number=a.number,
        status=a.status,
        warehouse=WarehouseRef(id=wh.id, code=wh.code, name=wh.name),
        date=a.adjustment_date,
        reason=a.reason,
        notes=a.notes,
        confirmed_at=a.confirmed_at,
        confirmed_by=refs.get(a.confirmed_by) if a.confirmed_by else None,
        lines=[
            AdjustmentLineOut(
                id=ln.id,
                line_no=ln.line_no,
                product=ProductRef(
                    id=ln.product_id,
                    sku=prods[ln.product_id][0].sku,
                    name=prods[ln.product_id][0].name,
                    uom_code=prods[ln.product_id][1],
                ),
                quantity_delta=ln.quantity_delta,
                unit_cost=ln.unit_cost,
                note=ln.note,
            )
            for ln in a.lines
        ],
        related=inv.move_refs(db, "inventory_adjustment", a.id),
        version=a.version,
        created_at=a.created_at,
        created_by=refs.get(a.created_by) if a.created_by else None,
        updated_at=a.updated_at,
        updated_by=refs.get(a.updated_by) if a.updated_by else None,
    )


def get_adjustment(db: Session, aid: uuid.UUID) -> AdjustmentOut:
    return adjustment_out(db, load_adjustment(db, aid))


# ------------------------------------------------------------------------------ lineas
def _check_lines(db: Session, lines: list[AdjustmentLineIn]) -> dict[uuid.UUID, Product]:
    ids = [ln.product_id for ln in lines]
    prods = {p.id: p for p in db.execute(select(Product).where(Product.id.in_(ids))).scalars()}
    seen: set[uuid.UUID] = set()
    for i, ln in enumerate(lines):
        pr = prods.get(ln.product_id)
        if pr is None:
            raise _err(422, "INVALID_REFERENCE", f"lines[{i}].product_id", "El producto no existe")
        if pr.type != "storable":
            raise _err(422, "PRODUCT_NOT_STORABLE", f"lines[{i}].product_id", "El producto no es almacenable")
        if ln.product_id in seen:
            raise _err(422, "DUPLICATE_PRODUCT", f"lines[{i}].product_id", "Producto repetido en el ajuste")
        seen.add(ln.product_id)
        if ln.unit_cost is not None:
            if ln.quantity_delta < 0:
                raise _err(422, "UNIT_COST_NOT_ALLOWED", f"lines[{i}].unit_cost", "El coste solo se indica en entradas")
            if inv.company_qty_total(db, ln.product_id) > 0:
                raise _err(
                    422,
                    "UNIT_COST_NOT_ALLOWED",
                    f"lines[{i}].unit_cost",
                    "El coste solo se indica si el producto no tiene stock",
                )
    return prods


def _set_lines(db: Session, a: InventoryAdjustment, lines: list[AdjustmentLineIn]) -> None:
    _check_lines(db, lines)
    by_id = {ln.id: ln for ln in a.lines}
    for i, ln in enumerate(lines):
        if ln.id is not None and ln.id not in by_id:
            raise _err(422, "INVALID_REFERENCE", f"lines[{i}].id", "Linea inexistente")
    keep = {ln.id for ln in lines if ln.id}
    for old in [x for x in a.lines if x.id not in keep]:
        a.lines.remove(old)
    db.flush()
    # las lineas existentes conservan su line_no; las nuevas continuan la numeracion (sin choques de unicidad)
    nxt = max((x.line_no for x in a.lines), default=0) + 1
    for ln in lines:
        if ln.id is not None:
            cur = by_id[ln.id]
            cur.product_id, cur.quantity_delta, cur.unit_cost, cur.note = (
                ln.product_id,
                ln.quantity_delta,
                ln.unit_cost,
                ln.note,
            )
        else:
            a.lines.append(
                InventoryAdjustmentLine(
                    id=uuid7(),
                    company_id=a.company_id,
                    line_no=nxt,
                    product_id=ln.product_id,
                    quantity_delta=ln.quantity_delta,
                    unit_cost=ln.unit_cost,
                    note=ln.note,
                )
            )
            nxt += 1


_DUP_PRODUCT = {
    "inventory_adjustment_lines_adjustment_id_product_id_key": _err(
        422, "DUPLICATE_PRODUCT", "lines", "Producto repetido"
    )
}


# ------------------------------------------------------------------------------ operaciones
def _load_wh(db: Session, wid: uuid.UUID) -> Warehouse:
    w = db.get(Warehouse, wid)
    if w is None:
        raise unprocessable("warehouse_id", "INVALID_REFERENCE", "El almacen no existe")
    if not w.is_active:
        raise unprocessable("warehouse_id", "WAREHOUSE_INACTIVE", "El almacen esta inactivo")
    return w


def create_adjustment(p: Principal, data: AdjustmentIn) -> AdjustmentOut:
    db = p.db
    _load_wh(db, data.warehouse_id)
    d = data.date or today(db)
    num = next_document_number(db, "inventory_adjustment", d)
    a = InventoryAdjustment(
        id=uuid7(),
        company_id=p.active_company,
        series_id=num.series_id,
        fiscal_year_id=num.fiscal_year_id,
        number_seq=num.number_seq,
        number=num.number,
        warehouse_id=data.warehouse_id,
        adjustment_date=d,
        reason=data.reason,
        status="draft",
        notes=data.notes,
    )
    a.lines = []
    db.add(a)
    flush_checked(db)
    _set_lines(db, a, data.lines)
    flush_checked(db, _DUP_PRODUCT)
    return adjustment_out(db, load_adjustment(db, a.id))


def update_adjustment(p: Principal, aid: uuid.UUID, data: AdjustmentPatch) -> AdjustmentOut:
    db = p.db
    a = load_adjustment(db, aid)
    check_version(a, data.version)
    if a.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede modificar un ajuste en borrador")
    if data.warehouse_id is not None:
        _load_wh(db, data.warehouse_id)
        a.warehouse_id = data.warehouse_id
    if data.date is not None and data.date != a.adjustment_date:
        from erp.modules.purchasing.common import check_same_fiscal_year

        check_same_fiscal_year(db, a.fiscal_year_id, data.date)
        a.adjustment_date = data.date
    if data.reason is not None:
        a.reason = data.reason
    if "notes" in data.model_fields_set:
        a.notes = data.notes
    if data.lines is not None:
        _set_lines(db, a, data.lines)
    flush_checked(db, _DUP_PRODUCT)
    return adjustment_out(db, load_adjustment(db, a.id))


def cancel_adjustment(p: Principal, aid: uuid.UUID, version: int) -> AdjustmentOut:
    db = p.db
    a = load_adjustment(db, aid)
    check_version(a, version)
    if a.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Un ajuste confirmado no se cancela: se corrige con otro ajuste")
    a.status = "cancelled"
    flush_checked(db)
    return adjustment_out(db, load_adjustment(db, a.id))


def confirm_adjustment(p: Principal, aid: uuid.UUID, version: int) -> AdjustmentOut:
    db = p.db
    a = load_adjustment(db, aid)
    check_version(a, version)
    if a.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede confirmar un ajuste en borrador")
    if not a.lines:
        raise _err(422, "EMPTY_ADJUSTMENT", "lines", "El ajuste no tiene lineas")
    wh = _load_wh(db, a.warehouse_id)
    prods = {
        x.id: x for x in db.execute(select(Product).where(Product.id.in_([ln.product_id for ln in a.lines]))).scalars()
    }
    specs = []
    for i, ln in enumerate(a.lines):
        up = ln.quantity_delta > 0
        # el coste indicado solo vale si el producto no tiene stock; si ya lo tiene, se valora al coste medio vigente
        cost = ln.unit_cost if up and inv.company_qty_total(db, ln.product_id) <= 0 else None
        specs.append(
            inv.MoveSpec(
                product_id=ln.product_id,
                warehouse_id=a.warehouse_id,
                move_type="adjustment_in" if up else "adjustment_out",
                quantity=abs(ln.quantity_delta),
                unit_cost=cost,
                move_date=a.adjustment_date,
                source_type="inventory_adjustment",
                source_id=a.id,
                source_line_id=ln.id,
                field=f"lines[{i}].quantity_delta",
            )
        )
    inv.check_availability(db, a.warehouse_id, specs)
    moves = inv.record_moves(db, specs)
    a.status = "confirmed"
    a.confirmed_at = utcnow()
    a.confirmed_by = p.user.id
    flush_checked(db)
    by_line = {m.source_line_id: m for m in moves}
    emit(
        db,
        "InventoryAdjustmentConfirmed",
        "inventory_adjustment",
        a.id,
        {
            "adjustment_id": a.id,
            "number": a.number,
            "date": a.adjustment_date,
            "reason": a.reason,
            "warehouse": {"id": wh.id, "code": wh.code},
            "currency_code": inv.base_currency(db, a.company_id),
            "lines": [
                {
                    "line_id": ln.id,
                    "product_id": ln.product_id,
                    "sku": prods[ln.product_id].sku,
                    "category_id": prods[ln.product_id].category_id,
                    "quantity_delta": ln.quantity_delta,
                    "unit_cost": by_line[ln.id].unit_cost,
                    "value_delta": by_line[ln.id].total_value * by_line[ln.id].direction,
                    "move_id": by_line[ln.id].id,
                }
                for ln in a.lines
            ],
            "total_value_delta": sum((m.total_value * m.direction for m in moves), ZERO),
        },
    )
    return adjustment_out(db, load_adjustment(db, a.id))


# ------------------------------------------------------------------------------ listado
def list_stmt(
    params: ListParams,
    *,
    status: str | None,
    warehouse_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
) -> Select[Any]:
    cnt = (
        select(func.count())
        .select_from(InventoryAdjustmentLine)
        .where(InventoryAdjustmentLine.adjustment_id == InventoryAdjustment.id)
        .scalar_subquery()
    )
    stmt = select(
        InventoryAdjustment, Warehouse.code.label("wcode"), Warehouse.name.label("wname"), cnt.label("lines_count")
    ).join(Warehouse, Warehouse.id == InventoryAdjustment.warehouse_id)
    if status:
        stmt = stmt.where(InventoryAdjustment.status == status)
    if warehouse_id:
        stmt = stmt.where(InventoryAdjustment.warehouse_id == warehouse_id)
    if date_from:
        stmt = stmt.where(InventoryAdjustment.adjustment_date >= date_from)
    if date_to:
        stmt = stmt.where(InventoryAdjustment.adjustment_date <= date_to)
    if params.q:
        stmt = stmt.where(ilike_any(params.q, InventoryAdjustment.number, InventoryAdjustment.reason))
    return apply_sort(stmt, params, SORTABLE, ["-date", "-number"], InventoryAdjustment.id)


def list_items(rows: list[Any]) -> list[AdjustmentListItem]:
    return [
        AdjustmentListItem(
            id=r.InventoryAdjustment.id,
            number=r.InventoryAdjustment.number,
            status=r.InventoryAdjustment.status,
            date=r.InventoryAdjustment.adjustment_date,
            warehouse=WarehouseRef(id=r.InventoryAdjustment.warehouse_id, code=r.wcode, name=r.wname),
            reason=r.InventoryAdjustment.reason,
            lines_count=int(r.lines_count),
            version=r.InventoryAdjustment.version,
        )
        for r in rows
    ]
