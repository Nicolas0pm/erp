"""Auditoria (docs/03-api.md §1.6): solo lectura. Y estado del sistema (§1.7)."""

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from erp.modules.core import audit_service as svc
from erp.modules.core.schemas import AuditOut, SystemStatusOut
from erp.shared.csv_export import csv_response
from erp.shared.pagination import ListParams, Page, list_params, paginate
from erp.shared.security import Principal, require

router = APIRouter(tags=["audit"])
Params = Annotated[ListParams, Depends(list_params)]
View = Annotated[Principal, Depends(require("core.audit.view"))]
Export = Annotated[Principal, Depends(require("core.audit.export"))]
CompEdit = Annotated[Principal, Depends(require("core.company.edit"))]


@router.get("/audit-logs", response_model=Page[AuditOut], summary="Listar registros de auditoria")
def list_audit_logs(
    p: View,
    params: Params,
    user_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    parent_entity_id: uuid.UUID | None = None,
    action: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Page[AuditOut]:
    stmt = svc.audit_stmt(
        p, params, user_id=user_id, entity_type=entity_type, entity_id=entity_id,
        parent_entity_id=parent_entity_id, action=action, date_from=date_from, date_to=date_to,
    )  # fmt: skip
    rows, total = paginate(p.db, stmt, params)
    return Page(items=svc.to_out(p.db, rows), total=total, page=params.page, page_size=params.page_size)


@router.get("/audit-logs/export", response_class=StreamingResponse, summary="Exportar auditoria (CSV)")
def export_audit_logs(
    p: Export,
    params: Params,
    user_id: uuid.UUID | None = None,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    parent_entity_id: uuid.UUID | None = None,
    action: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> StreamingResponse:
    stmt = svc.audit_stmt(
        p, params, user_id=user_id, entity_type=entity_type, entity_id=entity_id,
        parent_entity_id=parent_entity_id, action=action, date_from=date_from, date_to=date_to,
    )  # fmt: skip
    cols = [
        ("fecha", lambda r: r.occurred_at),
        ("usuario_id", lambda r: r.user_id),
        ("entidad", lambda r: r.entity_type),
        ("entidad_id", lambda r: r.entity_id),
        ("accion", lambda r: r.action),
        ("cambios", lambda r: r.changes),
    ]
    return csv_response(p.db, stmt, cols, "auditoria.csv")


@router.get("/audit-logs/{audit_id}", response_model=AuditOut, summary="Detalle de auditoria")
def get_audit_log(audit_id: uuid.UUID, p: View) -> AuditOut:
    return svc.get_audit(p, audit_id)


@router.get("/admin/system-status", response_model=SystemStatusOut, summary="Estado del sistema")
def system_status(p: CompEdit) -> SystemStatusOut:
    return svc.system_status(p.db)
