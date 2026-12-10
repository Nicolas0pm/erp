"""Productos y categorias (RF-MAE-004/005)."""

import uuid
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.inventory import public as inventory_public
from erp.modules.masterdata.models import Product, ProductCategory, ProductTax, Tax, Uom
from erp.modules.masterdata.schemas import (
    CategoryCreate,
    CategoryOut,
    CategoryUpdate,
    ProductIn,
    ProductListItem,
    ProductOut,
    ProductPatch,
    StockSummary,
)
from erp.shared.dbutil import bump, check_version, flush_checked, user_refs
from erp.shared.errors import conflict, not_found, unprocessable
from erp.shared.ids import uuid7
from erp.shared.pagination import ListParams, apply_sort, escape_like, ilike_any, paginate
from erp.shared.security import Principal

SORTABLE = {
    "sku": Product.sku,
    "name": Product.name,
    "sale_price": Product.sale_price,
    "type": Product.type,
    "created_at": Product.created_at,
}
_BAD_REF = unprocessable("category_id", "INVALID_REFERENCE", "La categoria o la unidad no existe")


# ------------------------------------------------------------------ salida
def _out(p: Principal, pr: Product) -> ProductOut:
    db = p.db
    refs = user_refs(db, [pr.created_by, pr.updated_by])
    avg_cost = None
    summary = None
    if pr.type == "storable":
        if p.has("masterdata.product.view_cost"):  # coste medio ponderado por empresa; sin movimientos, el estandar
            avg_cost = inventory_public.avg_costs(db, [pr.id]).get(pr.id, pr.standard_cost)
        if p.has("inventory.stock.view"):
            t = inventory_public.stock_totals(db, [pr.id])[pr.id]
            summary = StockSummary(on_hand=t.on_hand, reserved=t.reserved, available=t.available, incoming=t.incoming)
    return ProductOut(
        id=pr.id, sku=pr.sku, name=pr.name, description=pr.description, type=pr.type, category_id=pr.category_id,
        uom_id=pr.uom_id, purchase_uom_id=pr.purchase_uom_id, sale_price=pr.sale_price,
        standard_cost=pr.standard_cost if p.has("masterdata.product.view_cost") else None,
        barcode=pr.barcode, sale_tax_ids=pr.tax_ids("sale"), purchase_tax_ids=pr.tax_ids("purchase"), notes=pr.notes,
        is_active=pr.is_active, image_url=pr.image_url, avg_cost=avg_cost, stock_summary=summary, version=pr.version,
        created_at=pr.created_at, created_by=refs.get(pr.created_by) if pr.created_by else None,
        updated_at=pr.updated_at, updated_by=refs.get(pr.updated_by) if pr.updated_by else None,
    )  # fmt: skip


def _load(db: Session, product_id: uuid.UUID) -> Product:
    pr = db.execute(
        select(Product)
        .where(Product.id == product_id)
        .options(selectinload(Product.tax_links))
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if pr is None:
        raise not_found("Producto")
    return pr


def get_product(p: Principal, product_id: uuid.UUID) -> ProductOut:
    return _out(p, _load(p.db, product_id))


def lookup(p: Principal, code: str) -> ProductOut:
    pr = (
        p.db.execute(
            select(Product)
            .where((Product.sku == code) | (Product.barcode == code))
            .options(selectinload(Product.tax_links))
        )
        .scalars()
        .first()
    )
    if pr is None:
        raise not_found("Producto")
    return _out(p, pr)


# ------------------------------------------------------------------ listado
def list_stmt(
    params: ListParams, type_: str | None, category_id: uuid.UUID | None, is_active: bool | None
) -> Select[Any]:
    stmt = (
        select(Product, ProductCategory.name.label("category_name"), Uom.code.label("uom_code"))
        .outerjoin(ProductCategory, ProductCategory.id == Product.category_id)
        .join(Uom, Uom.id == Product.uom_id)
    )
    if type_:
        stmt = stmt.where(Product.type == type_)
    if is_active is not None:
        stmt = stmt.where(Product.is_active.is_(is_active))
    if category_id:
        # la categoria elegida y todos sus descendientes (path materializado)
        sub = select(ProductCategory.path).where(ProductCategory.id == category_id).scalar_subquery()
        descendants = select(ProductCategory.id).where(ProductCategory.path.like(func.concat(sub, "%")))
        stmt = stmt.where(Product.category_id.in_(descendants))
    if params.q:
        stmt = stmt.where(ilike_any(params.q, Product.sku, Product.name, Product.barcode))
    allowed = {**SORTABLE, "category": ProductCategory.name, "uom": Uom.code}
    return apply_sort(stmt, params, allowed, ["name"], Product.id)


def list_products(
    p: Principal, params: ListParams, type_: str | None, category_id: uuid.UUID | None, is_active: bool | None
) -> tuple[list[ProductListItem], int]:
    rows, total = paginate(p.db, list_stmt(params, type_, category_id, is_active), params, scalars=False)
    return [
        ProductListItem(
            id=r.Product.id, sku=r.Product.sku, name=r.Product.name, type=r.Product.type, category_name=r.category_name,
            uom_code=r.uom_code, sale_price=r.Product.sale_price, is_active=r.Product.is_active,
        )
        for r in rows
    ], total  # fmt: skip


# ------------------------------------------------------------------ validaciones
def _check_taxes(db: Session, ids: list[uuid.UUID], scope: str, field: str) -> None:
    if not ids:
        return
    found = {t.id: t for t in db.execute(select(Tax).where(Tax.id.in_(ids))).scalars()}
    for i in ids:
        t = found.get(i)
        if t is None:
            raise unprocessable(field, "INVALID_REFERENCE", "El impuesto no existe")
        if t.scope != scope:
            raise unprocessable(field, "TAX_SCOPE_MISMATCH", "El impuesto no es del ambito indicado")


def _check_uoms(db: Session, uom_id: uuid.UUID, purchase_uom_id: uuid.UUID | None) -> None:
    uom = db.get(Uom, uom_id)
    if uom is None:
        raise unprocessable("uom_id", "INVALID_REFERENCE", "La unidad no existe")
    if purchase_uom_id is not None:
        pu = db.get(Uom, purchase_uom_id)
        if pu is None:
            raise unprocessable("purchase_uom_id", "INVALID_REFERENCE", "La unidad no existe")
        if pu.category_id != uom.category_id:
            raise unprocessable(
                "purchase_uom_id", "UOM_CATEGORY_MISMATCH", "La unidad de compra debe ser de la misma categoria"
            )


def _set_taxes(pr: Product, sale: list[uuid.UUID], purchase: list[uuid.UUID]) -> None:
    want = {(t, "sale") for t in sale} | {(t, "purchase") for t in purchase}
    have = {(link.tax_id, link.scope): link for link in pr.tax_links}
    for key, link in have.items():
        if key not in want:
            pr.tax_links.remove(link)
    for tax_id, scope in want - set(have):
        pr.tax_links.append(ProductTax(company_id=pr.company_id, tax_id=tax_id, scope=scope))


_DUP = {
    "products_company_id_sku_key": conflict("DUPLICATE", "Ya existe un producto con ese SKU"),
    "ux_products_barcode": conflict("DUPLICATE", "Ya existe un producto con ese codigo de barras"),
}


# ------------------------------------------------------------------ operaciones
def create_product(p: Principal, data: ProductIn) -> ProductOut:
    db = p.db
    _check_uoms(db, data.uom_id, data.purchase_uom_id)
    _check_taxes(db, data.sale_tax_ids, "sale", "sale_tax_ids")
    _check_taxes(db, data.purchase_tax_ids, "purchase", "purchase_tax_ids")
    pr = Product(
        id=uuid7(), company_id=p.active_company, sku=data.sku, name=data.name, description=data.description,
        type=data.type, category_id=data.category_id, uom_id=data.uom_id, purchase_uom_id=data.purchase_uom_id,
        sale_price=data.sale_price, standard_cost=data.standard_cost, barcode=data.barcode, notes=data.notes, is_active=True,
    )  # fmt: skip
    pr.tax_links = []
    _set_taxes(pr, list(dict.fromkeys(data.sale_tax_ids)), list(dict.fromkeys(data.purchase_tax_ids)))
    db.add(pr)
    flush_checked(db, _DUP, fk_error=_BAD_REF)
    return _out(p, _load(db, pr.id))


def update_product(p: Principal, product_id: uuid.UUID, data: ProductPatch) -> ProductOut:
    db = p.db
    pr = _load(db, product_id)
    check_version(pr, data.version)
    sent = data.model_fields_set - {"version", "sale_tax_ids", "purchase_tax_ids"}
    if ("uom_id" in sent and data.uom_id != pr.uom_id) or ("type" in sent and data.type != pr.type):
        if inventory_public.has_moves(db, pr.id):
            raise conflict("UOM_LOCKED", "No se cambia la unidad base ni el tipo con movimientos de stock")
    new_uom = data.uom_id if "uom_id" in sent and data.uom_id else pr.uom_id
    new_pu = data.purchase_uom_id if "purchase_uom_id" in sent else pr.purchase_uom_id
    if {"uom_id", "purchase_uom_id"} & sent:
        _check_uoms(db, new_uom, new_pu)
    if data.sale_tax_ids is not None:
        _check_taxes(db, data.sale_tax_ids, "sale", "sale_tax_ids")
    if data.purchase_tax_ids is not None:
        _check_taxes(db, data.purchase_tax_ids, "purchase", "purchase_tax_ids")
    required = {"sku", "name", "type", "uom_id", "sale_price", "standard_cost"}
    for k in sent:
        v = getattr(data, k)
        if v is None and k in required:
            continue
        setattr(pr, k, v)
    if data.sale_tax_ids is not None or data.purchase_tax_ids is not None:
        bump(pr, "sku")
        _set_taxes(
            pr,
            list(dict.fromkeys(data.sale_tax_ids)) if data.sale_tax_ids is not None else pr.tax_ids("sale"),
            list(dict.fromkeys(data.purchase_tax_ids)) if data.purchase_tax_ids is not None else pr.tax_ids("purchase"),
        )
    flush_checked(db, _DUP, fk_error=_BAD_REF)
    return _out(p, _load(db, pr.id))


def set_active(p: Principal, product_id: uuid.UUID, version: int, active: bool) -> ProductOut:
    pr = _load(p.db, product_id)
    check_version(pr, version)
    pr.is_active = active
    flush_checked(p.db)
    return _out(p, _load(p.db, pr.id))


def delete_product(p: Principal, product_id: uuid.UUID) -> None:
    pr = _load(p.db, product_id)
    p.db.delete(pr)
    flush_checked(
        p.db,
        fk_error=conflict("HAS_DEPENDENCIES", "El producto tiene movimientos o documentos: solo se puede desactivar"),
    )


# ------------------------------------------------------------------ categorias
def list_categories(db: Session) -> list[CategoryOut]:
    rows = db.execute(select(ProductCategory).order_by(ProductCategory.path, ProductCategory.name)).scalars()
    return [CategoryOut.model_validate(c) for c in rows]


def _cat(db: Session, cid: uuid.UUID) -> ProductCategory:
    c = db.get(ProductCategory, cid)
    if c is None:
        raise not_found("Categoria")
    return c


_CAT_DUP = {
    "ux_product_categories_name": conflict("DUPLICATE", "Ya existe una categoria con ese nombre en el mismo nivel")
}


def create_category(p: Principal, data: CategoryCreate) -> CategoryOut:
    db = p.db
    cid = uuid7()
    parent = _cat(db, data.parent_id) if data.parent_id else None
    c = ProductCategory(
        id=cid, company_id=p.active_company, parent_id=parent.id if parent else None, name=data.name,
        path=f"{parent.path if parent else '/'}{cid}/", depth=(parent.depth + 1) if parent else 1, is_active=True,
    )  # fmt: skip
    db.add(c)
    flush_checked(db, _CAT_DUP)
    return CategoryOut.model_validate(c)


def update_category(p: Principal, category_id: uuid.UUID, data: CategoryUpdate) -> CategoryOut:
    db = p.db
    c = _cat(db, category_id)
    check_version(c, data.version)
    if data.name is not None:
        c.name = data.name
    if "parent_id" in data.model_fields_set and data.parent_id != c.parent_id:
        new_parent = _cat(db, data.parent_id) if data.parent_id else None
        if new_parent is not None and (new_parent.id == c.id or new_parent.path.startswith(c.path)):
            raise conflict("CATEGORY_CYCLE", "La categoria no puede colgar de si misma ni de un descendiente")
        old_path, old_depth = c.path, c.depth
        c.parent_id = new_parent.id if new_parent else None
        c.path = f"{new_parent.path if new_parent else '/'}{c.id}/"
        c.depth = (new_parent.depth + 1) if new_parent else 1
        # descendientes: se reescribe el prefijo de la ruta y la profundidad
        for d in db.execute(
            select(ProductCategory).where(ProductCategory.path.like(escape_like(old_path) + "_%", escape="\\"))
        ).scalars():
            d.path = c.path + d.path[len(old_path) :]
            d.depth = d.depth - old_depth + c.depth
    flush_checked(db, _CAT_DUP)
    return CategoryOut.model_validate(c)


def delete_category(p: Principal, category_id: uuid.UUID) -> None:
    c = _cat(p.db, category_id)
    p.db.delete(c)
    flush_checked(p.db, fk_error=conflict("HAS_DEPENDENCIES", "La categoria tiene subcategorias o productos"))
