"""Almacenes (RF-INV-001), stock, movimientos, kardex y ajustes (RF-INV-003..007, 009, 012)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.inventory.models import Warehouse
from erp.modules.inventory.public import has_stock
from erp.modules.inventory.schemas import WarehouseCreate, WarehouseOut, WarehousePatch
from erp.shared.dbutil import check_version, flush_checked
from erp.shared.errors import conflict, not_found
from erp.shared.schemas import AddressOut
from erp.shared.security import Principal

_DUP = {"warehouses_company_id_code_key": conflict("DUPLICATE", "Ya existe un almacen con ese codigo")}


def _out(w: Warehouse) -> WarehouseOut:
    has_addr = any([w.street, w.city, w.postal_code, w.province, w.country_code])
    addr = AddressOut(street=w.street, street2=w.street2, city=w.city, postal_code=w.postal_code,
                      province=w.province, country_code=w.country_code) if has_addr else None  # fmt: skip
    return WarehouseOut(id=w.id, code=w.code, name=w.name, address=addr, allow_negative_stock=w.allow_negative_stock,
                        is_active=w.is_active, version=w.version)  # fmt: skip


def _get(db: Session, wid: uuid.UUID) -> Warehouse:
    w = db.get(Warehouse, wid)
    if w is None:
        raise not_found("Almacen")
    return w


def list_warehouses(db: Session, is_active: bool | None) -> list[WarehouseOut]:
    q = select(Warehouse).order_by(Warehouse.code)
    if is_active is not None:
        q = q.where(Warehouse.is_active.is_(is_active))
    return [_out(w) for w in db.execute(q).scalars()]


def get_warehouse(db: Session, wid: uuid.UUID) -> WarehouseOut:
    return _out(_get(db, wid))


def _apply_address(w: Warehouse, a: object) -> None:
    for f in ("street", "street2", "city", "postal_code", "province", "country_code"):
        setattr(w, f, getattr(a, f))


def create_warehouse(p: Principal, data: WarehouseCreate) -> WarehouseOut:
    w = Warehouse(company_id=p.active_company, code=data.code, name=data.name,
                  allow_negative_stock=data.allow_negative_stock, is_active=True)  # fmt: skip
    if data.address:
        _apply_address(w, data.address)
    p.db.add(w)
    flush_checked(p.db, _DUP)
    return _out(w)


def update_warehouse(p: Principal, wid: uuid.UUID, data: WarehousePatch) -> WarehouseOut:
    w = _get(p.db, wid)
    check_version(w, data.version)
    if data.code is not None:
        w.code = data.code
    if data.name is not None:
        w.name = data.name
    if data.allow_negative_stock is not None:
        w.allow_negative_stock = data.allow_negative_stock
    if data.address is not None:
        _apply_address(w, data.address)
    flush_checked(p.db, _DUP)
    return _out(w)


def set_active(p: Principal, wid: uuid.UUID, version: int, active: bool) -> WarehouseOut:
    w = _get(p.db, wid)
    check_version(w, version)
    if not active and has_stock(p.db, w.id):
        raise conflict("WAREHOUSE_HAS_STOCK", "El almacen tiene existencias")
    w.is_active = active
    flush_checked(p.db)
    return _out(w)
