"""Almacenes (docs/03-api.md §3, solo la parte de maestros del inventario)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from erp.modules.inventory import service as svc
from erp.modules.inventory.schemas import WarehouseCreate, WarehouseOut, WarehousePatch
from erp.shared.schemas import VersionIn
from erp.shared.security import Principal, require

router = APIRouter(prefix="/inventory/warehouses", tags=["inventory"])
View = Annotated[Principal, Depends(require("inventory.warehouse.view"))]
Create = Annotated[Principal, Depends(require("inventory.warehouse.create"))]
Edit = Annotated[Principal, Depends(require("inventory.warehouse.edit"))]


@router.get("", response_model=list[WarehouseOut], summary="Almacenes")
def list_warehouses(p: View, is_active: bool | None = None) -> list[WarehouseOut]:
    return svc.list_warehouses(p.db, is_active)


@router.post("", response_model=WarehouseOut, status_code=201, summary="Crear almacen")
def create_warehouse(body: WarehouseCreate, p: Create) -> WarehouseOut:
    return svc.create_warehouse(p, body)


@router.get("/{warehouse_id}", response_model=WarehouseOut, summary="Detalle de almacen")
def get_warehouse(warehouse_id: uuid.UUID, p: View) -> WarehouseOut:
    return svc.get_warehouse(p.db, warehouse_id)


@router.patch("/{warehouse_id}", response_model=WarehouseOut, summary="Actualizar almacen")
def update_warehouse(warehouse_id: uuid.UUID, body: WarehousePatch, p: Edit) -> WarehouseOut:
    return svc.update_warehouse(p, warehouse_id, body)


@router.post("/{warehouse_id}/deactivate", response_model=WarehouseOut, summary="Desactivar almacen")
def deactivate_warehouse(warehouse_id: uuid.UUID, body: VersionIn, p: Edit) -> WarehouseOut:
    return svc.set_active(p, warehouse_id, body.version, False)


@router.post("/{warehouse_id}/activate", response_model=WarehouseOut, summary="Activar almacen")
def activate_warehouse(warehouse_id: uuid.UUID, body: VersionIn, p: Edit) -> WarehouseOut:
    return svc.set_active(p, warehouse_id, body.version, True)
