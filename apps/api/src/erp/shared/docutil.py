"""Utilidades comunes de documentos comerciales (compras y ventas): numeracion, ejercicio, sellos y lineas."""

import uuid
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core.models import FiscalYear
from erp.modules.inventory.models import Warehouse
from erp.modules.masterdata.models import Partner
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


def new_number(
    db: Session, document_type: str, d: date, *, series_id: uuid.UUID | None = None, enforce_date_order: bool = False
) -> AssignedNumber:
    """Numero sin saltos; los errores de ejercicio usan los codigos del contrato (NO_FISCAL_YEAR / FISCAL_YEAR_CLOSED)."""
    try:
        return next_document_number(db, document_type, d, series_id=series_id, enforce_date_order=enforce_date_order)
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


def apply_to_installments(doc: Any, amount: Decimal) -> None:
    """Reduce el pendiente de los vencimientos (el mas antiguo primero) de una factura (venta o compra)."""
    left = amount
    for x in sorted(doc.installments, key=lambda x: (x.due_date, x.seq)):
        take = min(x.amount_residual, left)
        x.amount_residual -= take
        left -= take


def restore_installments(doc: Any, amount: Decimal) -> None:
    left = amount
    for x in sorted(doc.installments, key=lambda x: (x.due_date, x.seq)):
        give = min(x.amount - x.amount_residual, left)
        x.amount_residual += give
        left -= give


def refresh_payment_status(doc: Any) -> None:
    doc.payment_status = (
        "paid" if doc.amount_residual == 0 else ("pending" if doc.amount_residual == doc.amount_total else "partial")
    )
