"""Aislamiento multiempresa (ADR-007, RNF-SEG-006): filtro automatico y asignacion de company_id.

Capas: (1) company_id de la sesion validado en cada peticion (security.py); (2) este filtro en cada
SELECT/UPDATE/DELETE ORM; (3) FKs compuestas en la BD. Sin contexto de empresa, una consulta sobre
un modelo con TenantMixin FALLA (TenantContextMissing) salvo `execution_options(skip_tenant=True)`:
asi un acceso que olvida el filtro queda detectado en los tests en vez de filtrar datos.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

from sqlalchemy import event, text
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria
from sqlalchemy.sql.util import find_tables

from erp.shared.context import get_ctx
from erp.shared.db import Base, TenantMixin


class TenantContextMissing(RuntimeError):
    pass


class CrossTenantWrite(RuntimeError):
    pass


_tenant_tables: frozenset[str] | None = None


def tenant_table_names() -> frozenset[str]:
    global _tenant_tables
    if _tenant_tables is None:
        _tenant_tables = frozenset(
            str(getattr(m.local_table, "name", "")) for m in Base.registry.mappers if issubclass(m.class_, TenantMixin)
        )
    return _tenant_tables


def _touches_tenant_model(state: ORMExecuteState) -> bool:
    if any(issubclass(m.class_, TenantMixin) for m in state.all_mappers):
        return True
    # select(func.count()).select_from(Modelo) no declara el mapper en las columnas: se miran las tablas
    names = tenant_table_names()
    return any(
        str(getattr(t, "name", "")) in names
        for t in find_tables(cast(Any, state.statement), check_columns=False, include_joins=False)
    )


def _apply_filter(state: ORMExecuteState) -> None:
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.execution_options.get("skip_tenant"):
        return
    if not _touches_tenant_model(state):
        return
    ctx = get_ctx(state.session) if isinstance(state.session, Session) else None
    cid = ctx.company_id if ctx else None
    if cid is None:
        raise TenantContextMissing("Consulta sobre un modelo multiempresa sin empresa activa")
    state.statement = state.statement.options(
        with_loader_criteria(TenantMixin, lambda cls: cls.company_id == cid, include_aliases=True)
    )


def _assign_company(session: Session, flush_context: Any, instances: Any) -> None:
    ctx = get_ctx(session)
    for obj in session.new:
        if not isinstance(obj, TenantMixin):
            continue
        if getattr(obj, "company_id", None) is None:
            if ctx is None or ctx.company_id is None:
                raise TenantContextMissing(f"{type(obj).__name__} sin company_id y sin empresa activa")
            obj.company_id = ctx.company_id
        elif ctx is not None and not ctx.system and ctx.company_id and obj.company_id != ctx.company_id:
            raise CrossTenantWrite(f"{type(obj).__name__}: company_id distinto de la empresa activa")


@contextmanager
def cross_tenant_writes(session: Session) -> Iterator[None]:
    """Permite crear filas de otra empresa dentro del bloque (el llamador ya valido los permisos del actor)."""
    ctx = get_ctx(session)
    if ctx is None:
        yield
        return
    prev = ctx.system
    ctx.system = True
    try:
        yield
    finally:
        ctx.system = prev


def install_tenancy() -> None:
    event.listen(Session, "do_orm_execute", _apply_filter)
    event.listen(Session, "before_flush", _assign_company)


def tenant_sql(company_id: uuid.UUID | None) -> dict[str, Any]:
    """Helper para SQL crudo (informes): exige el parametro :company_id.

    Uso: `db.execute(text("select ... where company_id = :company_id"), tenant_sql(cid))`.
    """
    if company_id is None:
        raise TenantContextMissing("tenant_sql() requiere company_id")
    return {"company_id": company_id}


__all__ = ["CrossTenantWrite", "TenantContextMissing", "cross_tenant_writes", "install_tenancy", "tenant_sql", "text"]
