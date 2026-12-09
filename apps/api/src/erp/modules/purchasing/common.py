"""Utilidades internas de compras: numeracion, ejercicio, instantaneas, progreso de ordenes y sellos."""

import uuid
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from erp.modules.core.models import FiscalYear
from erp.modules.inventory.models import Warehouse
from erp.modules.masterdata.models import Partner, Product
from erp.modules.purchasing.models import PurchaseOrderLine
from erp.shared.commercial import (
    PartnerSnapshot,
    WarehouseRef,
    partner_snapshot,
    snapshot_out,
)
from erp.shared.dbutil import user_refs
from erp.shared.errors import AppError, FieldError, conflict, not_found, unprocessable
from erp.shared.numbering import AssignedNumber, next_document_number
from erp.shared.schemas import UserRef

ZERO = Decimal(0)
RECEIVABLE_STATES = ("confirmed", "received_partial")
INVOICEABLE_STATES = ("confirmed", "received_partial", "received", "closed")


def new_number(db: Session, document_type: str, d: date) -> AssignedNumber:
    """Numero sin saltos; los errores de ejercicio usan los codigos del contrato (NO_FISCAL_YEAR / FISCAL_YEAR_CLOSED)."""
    try:
        return next_document_number(db, document_type, d)
    except AppError as exc:
        if exc.code != "NO_OPEN_FISCAL_YEAR":
            raise
        closed = db.execute(
            select(FiscalYear.id).where(FiscalYear.start_date <= d, FiscalYear.end_date >= d).limit(1)
        ).first()
        if closed is not None:
            raise conflict("FISCAL_YEAR_CLOSED", "El ejercicio de la fecha del documento esta cerrado") from exc
        raise conflict("NO_FISCAL_YEAR", "No hay un ejercicio para la fecha del documento") from exc


def check_same_fiscal_year(db: Session, fiscal_year_id: uuid.UUID, d: date) -> None:
    """El numero ya consume el ejercicio de la fecha original: la nueva fecha debe seguir dentro de el."""
    fy = db.get(FiscalYear, fiscal_year_id)
    if fy is None or not (fy.start_date <= d <= fy.end_date):
        raise conflict("DATE_OUTSIDE_FISCAL_YEAR", "La fecha esta fuera del ejercicio del numero asignado")


def drafted_by_order_line(db: Session, order_line_ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """Cantidad ya incluida en facturas de proveedor en borrador (para no ofrecerla dos veces)."""
    from erp.modules.purchasing.models import SupplierInvoice, SupplierInvoiceLine

    if not order_line_ids:
        return {}
    rows = db.execute(
        select(SupplierInvoiceLine.order_line_id, func.sum(SupplierInvoiceLine.quantity))
        .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.invoice_id)
        .where(SupplierInvoiceLine.order_line_id.in_(order_line_ids), SupplierInvoice.status == "draft")
        .group_by(SupplierInvoiceLine.order_line_id)
    ).all()
    return {r[0]: Decimal(r[1]) for r in rows if r[0] is not None}


def load_warehouse(db: Session, warehouse_id: uuid.UUID, field: str = "warehouse_id") -> Warehouse:
    w = db.get(Warehouse, warehouse_id)
    if w is None:
        raise unprocessable(field, "INVALID_REFERENCE", "El almacen no existe")
    if not w.is_active:
        raise unprocessable(field, "WAREHOUSE_INACTIVE", "El almacen esta inactivo")
    return w


def warehouse_ref(db: Session, warehouse_id: uuid.UUID) -> WarehouseRef:
    w = db.get(Warehouse, warehouse_id)
    if w is None:
        raise not_found("Almacen")
    return WarehouseRef(id=w.id, code=w.code, name=w.name)


def snapshot_for(
    db: Session, raw: dict[str, Any] | None, partner_id: uuid.UUID, address_id: uuid.UUID | None
) -> PartnerSnapshot:
    """Instantanea congelada si existe; si no (borrador), los datos vivos del tercero."""
    if raw is not None:
        return snapshot_out(raw)
    partner = db.get(Partner, partner_id)
    if partner is None:
        raise not_found("Tercero")
    return snapshot_out(partner_snapshot(db, partner, address_id))


def stamps(db: Session, obj: Any) -> dict[str, Any]:
    refs = user_refs(db, [obj.created_by, obj.updated_by])
    return {
        "created_at": obj.created_at,
        "created_by": refs.get(obj.created_by) if obj.created_by else None,
        "updated_at": obj.updated_at,
        "updated_by": refs.get(obj.updated_by) if obj.updated_by else None,
    }


def user_ref(db: Session, uid: uuid.UUID | None) -> UserRef | None:
    return user_refs(db, [uid]).get(uid) if uid else None


def order_progress(db: Session, order_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str]]:
    """(receipt_status, invoice_status) de cada orden en una sola consulta."""
    if not order_ids:
        return {}
    storable = Product.type == "storable"
    rows = db.execute(
        select(
            PurchaseOrderLine.order_id,
            func.count().label("n"),
            func.coalesce(func.sum(case((storable, 1), else_=0)), 0).label("n_rec"),
            func.coalesce(
                func.sum(case((storable & (PurchaseOrderLine.qty_received >= PurchaseOrderLine.quantity), 1), else_=0)),
                0,
            ).label("n_rec_done"),
            func.coalesce(func.sum(case((storable, PurchaseOrderLine.qty_received), else_=0)), 0).label("q_rec"),
            func.coalesce(
                func.sum(case((PurchaseOrderLine.qty_invoiced >= PurchaseOrderLine.quantity, 1), else_=0)), 0
            ).label("n_inv_done"),
            func.coalesce(func.sum(PurchaseOrderLine.qty_invoiced), 0).label("q_inv"),
        )
        .outerjoin(Product, Product.id == PurchaseOrderLine.product_id)
        .where(PurchaseOrderLine.order_id.in_(order_ids))
        .group_by(PurchaseOrderLine.order_id)
    ).all()
    out: dict[uuid.UUID, tuple[str, str]] = {}
    for r in rows:
        if r.n_rec == 0 or r.n_rec_done == r.n_rec:
            receipt = "received"
        elif r.q_rec > 0:
            receipt = "partial"
        else:
            receipt = "pending"
        invoice = "invoiced" if r.n_inv_done == r.n else ("partial" if r.q_inv > 0 else "pending")
        out[r.order_id] = (receipt, invoice)
    for oid in order_ids:
        out.setdefault(oid, ("pending", "pending"))
    return out


def sync_lines(
    db: Session,
    current: list[Any],
    resolved: list[Any],
    results: list[Any],
    *,
    create: Callable[[Any, Any, int], Any],
    update: Callable[[Any, Any, Any, int], None],
) -> None:
    """Reemplazo completo de lineas (03 §0.1): con `id` se actualiza, sin `id` se crea, las que faltan se borran."""
    by_id = {ln.id: ln for ln in current}
    for i, r in enumerate(resolved):
        if r.id is not None and r.id not in by_id:
            raise AppError(
                422,
                "VALIDATION_ERROR",
                "Linea inexistente",
                errors=[FieldError(field=f"lines[{i}].id", code="INVALID_REFERENCE")],
            )
    keep = {r.id for r in resolved if r.id is not None}
    reorder = [by_id[r.id] for idx, r in enumerate(resolved, 1) if r.id is not None and by_id[r.id].line_no != idx]
    if reorder:
        # evita choques transitorios en unique (documento, line_no) al reordenar; sin ruido de auditoria
        db.flush()
        db.info["no_audit"] = True
        try:
            for n, ln in enumerate(reorder):
                ln.line_no = 1_000_000 + n
            db.flush()
        finally:
            db.info.pop("no_audit", None)
    for ln in [ln for ln in current if ln.id not in keep]:
        current.remove(ln)
    db.flush()
    for idx, (r, res) in enumerate(zip(resolved, results, strict=True), 1):
        if r.id is not None:
            update(by_id[r.id], r, res, idx)
        else:
            current.append(create(r, res, idx))
