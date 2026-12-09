"""Consulta de auditoria (RF-NUC-009). Solo lectura: no hay endpoints de escritura."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Select, select, text
from sqlalchemy.orm import Session

from erp.modules.core.models import AuditLog
from erp.modules.core.schemas import AuditOut, SystemStatusOut
from erp.shared.dbutil import user_refs
from erp.shared.errors import not_found
from erp.shared.pagination import ListParams, apply_sort
from erp.shared.security import Principal

SORTABLE = {"occurred_at": AuditLog.occurred_at, "action": AuditLog.action, "entity_type": AuditLog.entity_type}
DB_LIMIT_BYTES = 1024**3  # 1 GB de Neon Free (RK-01)


def audit_stmt(
    p: Principal,
    params: ListParams,
    *,
    user_id: uuid.UUID | None,
    entity_type: str | None,
    entity_id: uuid.UUID | None,
    parent_entity_id: uuid.UUID | None,
    action: str | None,
    date_from: date | None,
    date_to: date | None,
) -> Select[Any]:
    # AuditLog no es TenantMixin (company_id es nulable): el filtro por empresa es explicito aqui.
    stmt = select(AuditLog).where(AuditLog.company_id == p.active_company)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if parent_entity_id:
        stmt = stmt.where(AuditLog.parent_entity_id == parent_entity_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if date_from:
        stmt = stmt.where(AuditLog.occurred_at >= datetime.combine(date_from, time.min, tzinfo=UTC))
    if date_to:
        stmt = stmt.where(AuditLog.occurred_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=UTC))
    return apply_sort(stmt, params, SORTABLE, ["-occurred_at"], AuditLog.id)


def to_out(db: Session, rows: list[AuditLog]) -> list[AuditOut]:
    refs = user_refs(db, [r.user_id for r in rows])
    return [
        AuditOut(
            id=r.id, occurred_at=r.occurred_at, user=refs.get(r.user_id) if r.user_id else None,
            entity_type=r.entity_type, entity_id=r.entity_id, parent_entity_type=r.parent_entity_type,
            parent_entity_id=r.parent_entity_id, action=r.action, changes=r.changes,
            request_id=r.request_id, ip=str(r.ip) if r.ip else None,
        )
        for r in rows
    ]  # fmt: skip


def get_audit(p: Principal, audit_id: uuid.UUID) -> AuditOut:
    row = (
        p.db.execute(select(AuditLog).where(AuditLog.id == audit_id, AuditLog.company_id == p.active_company))
        .scalars()
        .first()
    )
    if row is None:
        raise not_found("Registro de auditoria")
    return to_out(p.db, [row])[0]


def system_status(db: Session) -> SystemStatusOut:
    try:
        with db.begin_nested():
            size = db.execute(text("select pg_database_size(current_database())")).scalar_one()
    except Exception:  # PGlite u otros motores sin esa funcion
        size = None
    return SystemStatusOut(
        db_size_bytes=size, db_limit_bytes=DB_LIMIT_BYTES, last_backup_at=None, last_integrity_check=None
    )
