"""Eventos de dominio contables (ADR-013): se escriben en la MISMA transaccion que el documento.

`domain_events` es append-only salvo las columnas de procesamiento (trigger). El payload es autosuficiente:
la futura contabilidad (F2) genera el asiento sin volver a leer los maestros. `schema_version` versiona el payload.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import insert
from sqlalchemy.orm import Session

from erp.shared.context import get_ctx
from erp.shared.ids import uuid7
from erp.shared.schemas import fmt_decimal

SCHEMA_VERSION = 1


def jsonable(v: Any) -> Any:
    """Convierte a tipos JSON (Decimal -> str, UUID -> str, fechas ISO) de forma recursiva."""
    if isinstance(v, Decimal):
        return fmt_decimal(v)
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [jsonable(x) for x in v]
    return v


def emit(
    db: Session,
    event_type: str,
    aggregate_type: str,
    aggregate_id: uuid.UUID,
    payload: dict[str, Any],
    *,
    company_id: uuid.UUID | None = None,
) -> uuid.UUID:
    from erp.modules.core.models import DomainEvent

    ctx = get_ctx(db)
    cid = company_id or (ctx.company_id if ctx else None)
    if cid is None:
        raise RuntimeError("emit() requiere empresa activa")
    eid = uuid7()
    db.flush()  # el agregado ya debe existir; el evento queda tras el documento
    db.execute(
        insert(DomainEvent.__table__).values(  # type: ignore[arg-type]
            id=eid,
            company_id=cid,
            event_type=event_type,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            payload=jsonable(payload),
            schema_version=SCHEMA_VERSION,
        )
    )
    return eid
