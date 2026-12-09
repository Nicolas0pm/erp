"""Salud: vivo (sin BD) y listo (con BD). Docs/03-api.md §1.7."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text

from erp import __version__
from erp.shared.db import get_engine
from erp.shared.errors import AppError
from erp.shared.security import public

router = APIRouter(prefix="/health", tags=["health"], dependencies=[Depends(public)])


class HealthOut(BaseModel):
    status: str
    version: str


@router.get("", response_model=HealthOut, summary="Servicio vivo (no toca la BD)")
def health() -> HealthOut:
    return HealthOut(status="ok", version=__version__)


@router.get("/ready", response_model=HealthOut, summary="Servicio listo (comprueba la BD)")
def ready() -> HealthOut:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("select 1"))
    except Exception as exc:
        raise AppError(503, "NOT_READY", "La base de datos no responde") from exc
    return HealthOut(status="ok", version=__version__)
