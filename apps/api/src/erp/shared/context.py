"""Contexto de la peticion. Vive en `Session.info["ctx"]`: las dependencias sincronas de FastAPI
se ejecutan en hilos distintos, asi que un ContextVar no se propagaria entre ellas."""

import uuid
from dataclasses import dataclass, field

from sqlalchemy.orm import Session


@dataclass
class RequestContext:
    user_id: uuid.UUID | None = None
    company_id: uuid.UUID | None = None
    request_id: str | None = None
    ip: str | None = None
    permissions: frozenset[str] = field(default_factory=frozenset)
    # True solo en tareas de sistema (seed, CLI): permite escribir en cualquier empresa.
    system: bool = False


def get_ctx(session: Session) -> RequestContext | None:
    ctx = session.info.get("ctx")
    return ctx if isinstance(ctx, RequestContext) else None


def set_ctx(session: Session, ctx: RequestContext) -> None:
    session.info["ctx"] = ctx
