"""Auditoria automatica (RF-NUC-008/009, ADR-009).

Captura en el evento `before_flush` de la sesion: por cada entidad `Auditable` creada, modificada
o borrada se anade una fila a `audit_log` EN LA MISMA TRANSACCION (si la operacion falla, tampoco
queda auditoria). La tabla es append-only en la BD (trigger + privilegios de erp_app).
Ademas, `record()` registra acciones de negocio explicitas (login, confirm, permission_change...).
"""

import datetime as dt
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import event, insert, inspect
from sqlalchemy.orm import Mapper, Session

from erp.modules.core.models import AuditLog
from erp.shared.clock import audit_now
from erp.shared.context import RequestContext, get_ctx
from erp.shared.db import Auditable, StampMixin, TenantMixin
from erp.shared.ids import uuid7

_NOISE = {"version", "created_at", "created_by", "updated_at", "updated_by"}
MASK = "***"
PENDING_KEY = "_audit_pending"


def _ser(v: Any) -> Any:
    if v is None or isinstance(v, bool | int | float | str):
        return v
    if isinstance(v, Decimal):
        return str(v)
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, dt.datetime | dt.date):
        return v.isoformat()
    if isinstance(v, bytes | bytearray | memoryview):
        return f"<{len(v)} bytes>"
    return str(v)


def _entity_type(obj: Auditable) -> str:
    return obj.__entity_type__ or str(obj.__tablename__)  # type: ignore[attr-defined]


def _ensure_id(obj: Any) -> uuid.UUID | None:
    if not hasattr(obj, "id"):  # p. ej. company_settings (PK = company_id)
        return getattr(obj, "company_id", None)
    if obj.id is None:
        obj.id = uuid7()
    return obj.id  # type: ignore[no-any-return]


def _parent(obj: Auditable) -> tuple[str | None, uuid.UUID | None]:
    if not obj.__audit_parent__:
        return None, None
    attr, ptype = obj.__audit_parent__
    parent = getattr(obj, attr, None)
    if parent is None:
        return None, None
    return ptype, _ensure_id(parent)


def _company_of(obj: Any, ctx: RequestContext | None) -> uuid.UUID | None:
    if isinstance(obj, TenantMixin) and obj.company_id is not None:
        return obj.company_id
    if type(obj).__name__ == "Company":
        return getattr(obj, "id", None)
    return ctx.company_id if ctx else None


def _row(
    obj: Auditable, action: str, changes: dict[str, list[Any]], ctx: RequestContext | None
) -> dict[str, Any] | None:
    if not changes and action == "update":
        return None
    ptype, pid = _parent(obj)
    eid = _ensure_id(obj)
    return {
        "id": uuid7(),
        "occurred_at": audit_now(),
        "company_id": _company_of(obj, ctx),
        "user_id": ctx.user_id if ctx else None,
        "entity_type": _entity_type(obj),
        "entity_id": eid,
        "parent_entity_type": ptype,
        "parent_entity_id": pid,
        "action": action,
        "changes": changes or None,
        "request_id": ctx.request_id if ctx else None,
        "ip": ctx.ip if ctx else None,
    }


def _columns(mapper: Mapper[Any]) -> list[str]:
    return [a.key for a in mapper.column_attrs]


def _mask(obj: Auditable, key: str, value: Any) -> Any:
    return MASK if key in obj.__audit_masked__ else _ser(value)


def _on_before_flush(session: Session, flush_context: Any, instances: Any) -> None:
    session.info.pop(PENDING_KEY, None)  # descarta restos de un flush fallido
    if session.info.get("no_audit"):
        return
    ctx = get_ctx(session)
    pending: list[dict[str, Any]] = []

    for obj in list(session.new):
        if not isinstance(obj, Auditable):
            continue
        st = inspect(obj)
        ch: dict[str, list[Any]] = {}
        for key in _columns(st.mapper):
            if key in _NOISE or key == "id":
                continue
            val = getattr(obj, key, None)
            if val is not None:
                ch[key] = [None, _mask(obj, key, val)]
        row = _row(obj, "create", ch, ctx)
        if row:
            pending.append(row)

    for obj in list(session.dirty):
        if not isinstance(obj, Auditable) or not session.is_modified(obj):
            continue
        st = inspect(obj)
        ch = {}
        for key in _columns(st.mapper):
            if key in _NOISE or key in obj.__audit_ignored__:
                continue
            hist = st.attrs[key].history
            if not hist.has_changes():
                continue
            old = hist.deleted[0] if hist.deleted else None
            new = hist.added[0] if hist.added else None
            if old == new:
                continue
            ch[key] = [_mask(obj, key, old), _mask(obj, key, new)]
        row = _row(obj, "update", ch, ctx)
        if row:
            pending.append(row)

    for obj in list(session.deleted):
        if not isinstance(obj, Auditable):
            continue
        st = inspect(obj)
        ch = {}
        for key in _columns(st.mapper):
            if key in _NOISE or key == "id":
                continue
            val = getattr(obj, key, None)
            if val is not None:
                ch[key] = [_mask(obj, key, val), None]
        row = _row(obj, "delete", ch, ctx)
        if row:
            pending.append(row)

    # Se escriben en after_flush (INSERT directo): el UoW no ordena AuditLog respecto a las entidades.
    session.info[PENDING_KEY] = pending


def _on_after_flush(session: Session, flush_context: Any) -> None:
    rows: list[dict[str, Any]] | None = session.info.pop(PENDING_KEY, None)
    if rows:
        session.connection().execute(insert(AuditLog.__table__), rows)  # type: ignore[arg-type]


def _on_stamps(session: Session, flush_context: Any, instances: Any) -> None:
    """created_by / updated_by desde el usuario de la peticion."""
    ctx = get_ctx(session)
    uid = ctx.user_id if ctx else None
    if uid is None:
        return
    for obj in session.new:
        if isinstance(obj, StampMixin):
            if obj.created_by is None:
                obj.created_by = uid
            obj.updated_by = uid
    for obj in session.dirty:
        if isinstance(obj, StampMixin) and session.is_modified(obj):
            obj.updated_by = uid


def install_audit() -> None:
    # Orden: tenancy (company_id) -> sellos (updated_by) -> auditoria.
    event.listen(Session, "before_flush", _on_stamps)
    event.listen(Session, "before_flush", _on_before_flush)
    event.listen(Session, "after_flush", _on_after_flush)


def record(
    session: Session,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None,
    changes: dict[str, Any] | None = None,
    *,
    company_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    parent: tuple[str, uuid.UUID] | None = None,
) -> None:
    """Entrada explicita de auditoria (login, login_failed, permission_change, confirm...)."""
    ctx = get_ctx(session)
    session.flush()  # las entidades referidas ya deben existir en la BD
    session.connection().execute(
        insert(AuditLog.__table__),  # type: ignore[arg-type]
        {
            "id": uuid7(),
            "occurred_at": audit_now(),
            "company_id": company_id if company_id is not None else (ctx.company_id if ctx else None),
            "user_id": user_id if user_id is not None else (ctx.user_id if ctx else None),
            "entity_type": entity_type,
            "entity_id": entity_id,
            "parent_entity_type": parent[0] if parent else None,
            "parent_entity_id": parent[1] if parent else None,
            "action": action,
            "changes": {k: v if isinstance(v, list | dict) else _ser(v) for k, v in (changes or {}).items()} or None,
            "request_id": ctx.request_id if ctx else None,
            "ip": ctx.ip if ctx else None,
        },
    )
