"""Inventario (docs/03-api.md §3): almacenes, stock, movimientos, kardex y ajustes."""

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from erp.modules.inventory import adjustments_service as adj_svc
from erp.modules.inventory import service as svc
from erp.modules.inventory import stock_service as stock_svc
from erp.modules.inventory.schemas import (
    AdjustmentIn,
    AdjustmentListItem,
    AdjustmentOut,
    AdjustmentPatch,
    IntegrityOut,
    KardexOut,
    StockMoveOut,
    StockRow,
    WarehouseCreate,
    WarehouseOut,
    WarehousePatch,
)
from erp.shared.csv_export import csv_response
from erp.shared.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ListParams, Page, list_params, paginate
from erp.shared.schemas import VersionIn
from erp.shared.security import Principal, require

wh_router = APIRouter(prefix="/inventory/warehouses", tags=["inventory"])
View = Annotated[Principal, Depends(require("inventory.warehouse.view"))]
Create = Annotated[Principal, Depends(require("inventory.warehouse.create"))]
Edit = Annotated[Principal, Depends(require("inventory.warehouse.edit"))]


@wh_router.get("", response_model=list[WarehouseOut], summary="Almacenes")
def list_warehouses(p: View, is_active: bool | None = None) -> list[WarehouseOut]:
    return svc.list_warehouses(p.db, is_active)


@wh_router.post("", response_model=WarehouseOut, status_code=201, summary="Crear almacen")
def create_warehouse(body: WarehouseCreate, p: Create) -> WarehouseOut:
    return svc.create_warehouse(p, body)


@wh_router.get("/{warehouse_id}", response_model=WarehouseOut, summary="Detalle de almacen")
def get_warehouse(warehouse_id: uuid.UUID, p: View) -> WarehouseOut:
    return svc.get_warehouse(p.db, warehouse_id)


@wh_router.patch("/{warehouse_id}", response_model=WarehouseOut, summary="Actualizar almacen")
def update_warehouse(warehouse_id: uuid.UUID, body: WarehousePatch, p: Edit) -> WarehouseOut:
    return svc.update_warehouse(p, warehouse_id, body)


@wh_router.post("/{warehouse_id}/deactivate", response_model=WarehouseOut, summary="Desactivar almacen")
def deactivate_warehouse(warehouse_id: uuid.UUID, body: VersionIn, p: Edit) -> WarehouseOut:
    return svc.set_active(p, warehouse_id, body.version, False)


@wh_router.post("/{warehouse_id}/activate", response_model=WarehouseOut, summary="Activar almacen")
def activate_warehouse(warehouse_id: uuid.UUID, body: VersionIn, p: Edit) -> WarehouseOut:
    return svc.set_active(p, warehouse_id, body.version, True)


# ------------------------------------------------------------------------------ stock, movimientos, kardex
stock_router = APIRouter(prefix="/inventory", tags=["inventory"])
Params = Annotated[ListParams, Depends(list_params)]
StockView = Annotated[Principal, Depends(require("inventory.stock.view"))]
StockExport = Annotated[Principal, Depends(require("inventory.stock.export"))]
StockApprove = Annotated[Principal, Depends(require("inventory.stock.approve"))]
AdjView = Annotated[Principal, Depends(require("inventory.adjustment.view"))]
AdjCreate = Annotated[Principal, Depends(require("inventory.adjustment.create"))]
AdjEdit = Annotated[Principal, Depends(require("inventory.adjustment.edit"))]
AdjApprove = Annotated[Principal, Depends(require("inventory.adjustment.approve"))]
AdjCancel = Annotated[Principal, Depends(require("inventory.adjustment.cancel"))]
AdjExport = Annotated[Principal, Depends(require("inventory.adjustment.export"))]
MoveType = Literal[
    "purchase_in", "sale_out", "adjustment_in", "adjustment_out", "transfer_out", "transfer_in",
    "customer_return_in", "supplier_return_out",
]  # fmt: skip
AdjStatus = Literal["draft", "confirmed", "cancelled"]


@stock_router.get("/stock", response_model=Page[StockRow], summary="Existencias por producto y almacen")
def list_stock(
    p: StockView, params: Params, product_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None, only_with_stock: bool = False, only_negative: bool = False,
) -> Page[StockRow]:  # fmt: skip
    items, total = stock_svc.list_stock(p, params, product_id=product_id, warehouse_id=warehouse_id,
                                        category_id=category_id, only_with_stock=only_with_stock, only_negative=only_negative)  # fmt: skip
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@stock_router.get("/stock/export", response_class=StreamingResponse, summary="Exportar existencias (CSV)")
def export_stock(
    p: StockExport, params: Params, product_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None, only_with_stock: bool = False, only_negative: bool = False,
) -> StreamingResponse:  # fmt: skip
    stmt = stock_svc.stock_stmt(params, product_id=product_id, warehouse_id=warehouse_id, category_id=category_id,
                                only_with_stock=only_with_stock, only_negative=only_negative)  # fmt: skip
    show_cost = p.has(stock_svc.VIEW_COST)
    cols: list[tuple[str, Any]] = [
        ("sku", lambda r: r.sku), ("producto", lambda r: r.pname), ("almacen", lambda r: r.wcode),
        ("existencias", lambda r: r.StockLevel.qty_on_hand), ("reservado", lambda r: r.StockLevel.qty_reserved),
        ("disponible", lambda r: r.StockLevel.qty_on_hand - r.StockLevel.qty_reserved),
    ]  # fmt: skip
    if show_cost:
        cols.append(("coste_medio", lambda r: r.avg_cost))
    return csv_response(p.db, stmt, cols, "existencias.csv", scalars=False)


@stock_router.get("/moves", response_model=Page[StockMoveOut], summary="Movimientos de stock")
def list_moves(
    p: StockView, params: Params, product_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None,
    move_type: MoveType | None = None, date_from: date | None = None, date_to: date | None = None,
    source_type: str | None = None,
) -> Page[StockMoveOut]:  # fmt: skip
    items, total = stock_svc.list_moves(p, params, product_id=product_id, warehouse_id=warehouse_id, move_type=move_type,
                                        date_from=date_from, date_to=date_to, source_type=source_type)  # fmt: skip
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@stock_router.get("/moves/export", response_class=StreamingResponse, summary="Exportar movimientos (CSV)")
def export_moves(
    p: StockExport, params: Params, product_id: uuid.UUID | None = None, warehouse_id: uuid.UUID | None = None,
    move_type: MoveType | None = None, date_from: date | None = None, date_to: date | None = None,
    source_type: str | None = None,
) -> StreamingResponse:  # fmt: skip
    stmt = stock_svc.moves_stmt(params, product_id=product_id, warehouse_id=warehouse_id, move_type=move_type,
                                date_from=date_from, date_to=date_to, source_type=source_type)  # fmt: skip
    show_cost = p.has(stock_svc.VIEW_COST)
    cols: list[tuple[str, Any]] = [
        ("fecha", lambda r: r.StockMove.move_date), ("tipo", lambda r: r.StockMove.move_type), ("sku", lambda r: r.sku),
        ("almacen", lambda r: r.wcode), ("cantidad", lambda r: r.StockMove.quantity * r.StockMove.direction),
    ]  # fmt: skip
    if show_cost:
        cols += [("coste_unitario", lambda r: r.StockMove.unit_cost), ("valor", lambda r: r.StockMove.total_value)]
    return csv_response(p.db, stmt, cols, "movimientos.csv", scalars=False)


@stock_router.get("/products/{product_id}/kardex", response_model=KardexOut, summary="Kardex de un producto")
def get_kardex(
    product_id: uuid.UUID, p: StockView, warehouse_id: uuid.UUID | None = None, date_from: date | None = None,
    date_to: date | None = None, page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> KardexOut:  # fmt: skip
    return stock_svc.kardex(p, product_id, warehouse_id, date_from, date_to, page, page_size)


@stock_router.get("/integrity-check", response_model=IntegrityOut, summary="Comprobar saldos contra movimientos")
def integrity_check(p: StockApprove) -> IntegrityOut:
    return stock_svc.integrity_check(p.db)


# ------------------------------------------------------------------------------ ajustes
@stock_router.get("/adjustments", response_model=Page[AdjustmentListItem], summary="Listar ajustes de inventario")
def list_adjustments(
    p: AdjView, params: Params, status: AdjStatus | None = None, warehouse_id: uuid.UUID | None = None,
    date_from: date | None = None, date_to: date | None = None,
) -> Page[AdjustmentListItem]:  # fmt: skip
    stmt = adj_svc.list_stmt(params, status=status, warehouse_id=warehouse_id, date_from=date_from, date_to=date_to)
    rows, total = paginate(p.db, stmt, params, scalars=False)
    return Page(items=adj_svc.list_items(rows), total=total, page=params.page, page_size=params.page_size)


@stock_router.get("/adjustments/export", response_class=StreamingResponse, summary="Exportar ajustes (CSV)")
def export_adjustments(
    p: AdjExport, params: Params, status: AdjStatus | None = None, warehouse_id: uuid.UUID | None = None,
    date_from: date | None = None, date_to: date | None = None,
) -> StreamingResponse:  # fmt: skip
    stmt = adj_svc.list_stmt(params, status=status, warehouse_id=warehouse_id, date_from=date_from, date_to=date_to)
    cols: list[tuple[str, Any]] = [
        ("numero", lambda r: r.InventoryAdjustment.number), ("fecha", lambda r: r.InventoryAdjustment.adjustment_date),
        ("almacen", lambda r: r.wcode), ("motivo", lambda r: r.InventoryAdjustment.reason),
        ("estado", lambda r: r.InventoryAdjustment.status),
    ]  # fmt: skip
    return csv_response(p.db, stmt, cols, "ajustes.csv", scalars=False)


@stock_router.post("/adjustments", response_model=AdjustmentOut, status_code=201, summary="Crear ajuste (borrador)")
def create_adjustment(body: AdjustmentIn, p: AdjCreate) -> AdjustmentOut:
    return adj_svc.create_adjustment(p, body)


@stock_router.get("/adjustments/{adjustment_id}", response_model=AdjustmentOut, summary="Detalle de ajuste")
def get_adjustment(adjustment_id: uuid.UUID, p: AdjView) -> AdjustmentOut:
    return adj_svc.get_adjustment(p.db, adjustment_id)


@stock_router.patch(
    "/adjustments/{adjustment_id}", response_model=AdjustmentOut, summary="Modificar ajuste en borrador"
)
def update_adjustment(adjustment_id: uuid.UUID, body: AdjustmentPatch, p: AdjEdit) -> AdjustmentOut:
    return adj_svc.update_adjustment(p, adjustment_id, body)


@stock_router.post(
    "/adjustments/{adjustment_id}/confirm", response_model=AdjustmentOut, summary="Aprobar y aplicar ajuste"
)
def confirm_adjustment(adjustment_id: uuid.UUID, body: VersionIn, p: AdjApprove) -> AdjustmentOut:
    return adj_svc.confirm_adjustment(p, adjustment_id, body.version)


@stock_router.post(
    "/adjustments/{adjustment_id}/cancel", response_model=AdjustmentOut, summary="Cancelar ajuste en borrador"
)
def cancel_adjustment(adjustment_id: uuid.UUID, body: VersionIn, p: AdjCancel) -> AdjustmentOut:
    return adj_svc.cancel_adjustment(p, adjustment_id, body.version)


router = APIRouter()
router.include_router(wh_router)
router.include_router(stock_router)
