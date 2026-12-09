"""Productos y categorias (docs/03-api.md §2.2)."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse

from erp.modules.masterdata import products_service as svc
from erp.modules.masterdata.schemas import (
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
    ProductIn,
    ProductListItem,
    ProductOut,
    ProductPatch,
)
from erp.shared.csv_export import csv_response
from erp.shared.pagination import ListParams, Page, list_params
from erp.shared.schemas import VersionIn
from erp.shared.security import Principal, require

router = APIRouter(tags=["products"])
Params = Annotated[ListParams, Depends(list_params)]
View = Annotated[Principal, Depends(require("masterdata.product.view"))]
Create = Annotated[Principal, Depends(require("masterdata.product.create"))]
Edit = Annotated[Principal, Depends(require("masterdata.product.edit"))]
Export = Annotated[Principal, Depends(require("masterdata.product.export"))]
CatView = Annotated[Principal, Depends(require("masterdata.category.view"))]
CatCreate = Annotated[Principal, Depends(require("masterdata.category.create"))]
CatEdit = Annotated[Principal, Depends(require("masterdata.category.edit"))]
ProductType = Literal["storable", "consumable", "service"]


@router.get("/products", response_model=Page[ProductListItem], summary="Listar productos")
def list_products(
    p: View,
    params: Params,
    type: ProductType | None = None,
    category_id: uuid.UUID | None = None,
    is_active: bool | None = None,
) -> Page[ProductListItem]:
    items, total = svc.list_products(p, params, type, category_id, is_active)
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.get("/products/export", response_class=StreamingResponse, summary="Exportar productos (CSV)")
def export_products(
    p: Export,
    params: Params,
    type: ProductType | None = None,
    category_id: uuid.UUID | None = None,
    is_active: bool | None = None,
) -> StreamingResponse:
    cols = [
        ("sku", lambda r: r[0].sku),
        ("nombre", lambda r: r[0].name),
        ("tipo", lambda r: r[0].type),
        ("categoria", lambda r: r[1]),
        ("unidad", lambda r: r[2]),
        ("precio_venta", lambda r: r[0].sale_price),
        ("activo", lambda r: r[0].is_active),
    ]
    return csv_response(p.db, svc.list_stmt(params, type, category_id, is_active), cols, "productos.csv", scalars=False)


@router.get("/products/lookup", response_model=ProductOut, summary="Buscar por SKU o codigo de barras exacto")
def lookup_product(p: View, code: Annotated[str, Query(min_length=1, max_length=64)]) -> ProductOut:
    return svc.lookup(p, code)


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED, summary="Crear producto")
def create_product(body: ProductIn, p: Create) -> ProductOut:
    return svc.create_product(p, body)


@router.get("/products/{product_id}", response_model=ProductOut, summary="Detalle de producto")
def get_product(product_id: uuid.UUID, p: View) -> ProductOut:
    return svc.get_product(p, product_id)


@router.patch("/products/{product_id}", response_model=ProductOut, summary="Actualizar producto")
def update_product(product_id: uuid.UUID, body: ProductPatch, p: Edit) -> ProductOut:
    return svc.update_product(p, product_id, body)


@router.post("/products/{product_id}/deactivate", response_model=ProductOut, summary="Desactivar producto")
def deactivate_product(product_id: uuid.UUID, body: VersionIn, p: Edit) -> ProductOut:
    return svc.set_active(p, product_id, body.version, False)


@router.post("/products/{product_id}/activate", response_model=ProductOut, summary="Activar producto")
def activate_product(product_id: uuid.UUID, body: VersionIn, p: Edit) -> ProductOut:
    return svc.set_active(p, product_id, body.version, True)


@router.delete(
    "/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Borrar producto sin referencias"
)
def delete_product(product_id: uuid.UUID, p: Edit) -> Response:
    svc.delete_product(p, product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/product-categories", response_model=list[CategoryOut], summary="Categorias (lista plana con ruta y profundidad)"
)
def list_product_categories(p: CatView) -> list[CategoryOut]:
    return svc.list_categories(p.db)


@router.post(
    "/product-categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED, summary="Crear categoria"
)
def create_product_category(body: CategoryCreate, p: CatCreate) -> CategoryOut:
    return svc.create_category(p, body)


@router.patch("/product-categories/{category_id}", response_model=CategoryOut, summary="Renombrar o mover categoria")
def update_product_category(category_id: uuid.UUID, body: CategoryUpdate, p: CatEdit) -> CategoryOut:
    return svc.update_category(p, category_id, body)


@router.delete("/product-categories/{category_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Borrar categoria")
def delete_product_category(category_id: uuid.UUID, p: CatEdit) -> Response:
    svc.delete_category(p, category_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
