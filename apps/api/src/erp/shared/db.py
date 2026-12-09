"""Motor, sesion, base declarativa y mixins. Una peticion = una transaccion (UoW)."""

import uuid
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, FetchedValue, ForeignKey, Integer, Uuid, create_engine, func, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    Session,
    declared_attr,
    mapped_column,
    sessionmaker,
)
from sqlalchemy.pool import NullPool

from erp.config import get_settings
from erp.shared.ids import uuid7


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True), uuid.UUID: Uuid(as_uuid=True)}


class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid7)


class TenantMixin:
    """Modelos con `company_id`: reciben el filtro automatico por empresa (tenancy.py)."""

    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id"))


class StampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True)
    # updated_at lo mantiene un trigger de la BD: FetchedValue hace que SQLAlchemy lo relea.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True)


class VersionedMixin:
    """Concurrencia optimista (ADR-014): SQLAlchemy incrementa `version` y la incluye en el WHERE."""

    version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))

    @declared_attr.directive
    def __mapper_args__(cls) -> dict[str, Any]:
        return {"version_id_col": cls.version}


class Auditable:
    """Marca los modelos cuya creacion/cambio/borrado se audita automaticamente (audit.py).

    `__entity_type__`: nombre en audit_log (por defecto la tabla).
    `__audit_parent__`: (atributo_relacion, entity_type_padre) para las lineas hijas.
    """

    __entity_type__: str | None = None
    __audit_parent__: tuple[str, str] | None = None
    __audit_masked__: frozenset[str] = frozenset()
    __audit_ignored__: frozenset[str] = frozenset()  # campos que no generan entrada (contadores, etc.)


Money = Decimal

_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def make_engine(url: str | None = None, **kw: Any) -> Engine:
    s = get_settings()
    if s.db_pool_size == 0:
        kw.setdefault("poolclass", NullPool)  # desarrollo con PGlite: no se retiene ninguna conexion
    else:
        kw.setdefault("pool_size", s.db_pool_size)
        kw.setdefault("max_overflow", s.db_max_overflow)
        kw.setdefault("pool_pre_ping", True)
    # prepare_threshold=None: compatible con PgBouncer en modo transaccion (Neon) y con PGlite.
    kw.setdefault("connect_args", {"prepare_threshold": None})
    return create_engine(url or s.database_url, **kw)


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = make_engine()
    return _engine


def get_sessionmaker() -> sessionmaker[Session]:
    global _factory
    if _factory is None:
        _factory = sessionmaker(bind=get_engine(), expire_on_commit=False, autoflush=True)
    return _factory


def reset_engine(engine: Engine | None = None) -> None:
    """Sustituye el motor global (tests / apagado)."""
    global _engine, _factory
    if _engine is not None and _engine is not engine:
        _engine.dispose()
    _engine = engine
    _factory = None


def get_db() -> Iterator[Session]:
    """Dependencia FastAPI: abre la sesion, commit al final o rollback si hay excepcion.

    Se declara con scope="function" en `deps.py` para que el commit ocurra ANTES de enviar la
    respuesta: un fallo de commit se convierte en 5xx en vez de perderse tras un 200.
    """
    db = get_sessionmaker()()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
