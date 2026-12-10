"""Paginacion, orden estable y busqueda (arquitectura 6.3, RNF-REN-004). Listas blancas siempre."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel
from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session

from erp.shared.errors import AppError

T = TypeVar("T")
DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 100


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


@dataclass(frozen=True)
class ListParams:
    page: int = 1
    page_size: int = DEFAULT_PAGE_SIZE
    sort: tuple[str, ...] = ()
    q: str | None = None

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def list_params(
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    sort: Annotated[str | None, Query(description="Campos separados por coma; prefijo '-' = descendente")] = None,
    q: Annotated[str | None, Query(max_length=100, description="Busqueda libre")] = None,
) -> ListParams:
    fields = tuple(s.strip() for s in sort.split(",") if s.strip()) if sort else ()
    return ListParams(page=page, page_size=page_size, sort=fields, q=(q.strip() or None) if q else None)


def apply_sort(
    stmt: Any,
    params: ListParams,
    allowed: Mapping[str, Any],
    default: Sequence[str],
    tiebreak: Any,
) -> Select[Any]:
    """Orden con lista blanca; siempre se anade `tiebreak` (id) para que el orden sea estable."""
    order: list[ColumnElement[Any]] = []
    for item in params.sort or tuple(default):
        desc = item.startswith("-")
        name = item.lstrip("-")
        col = allowed.get(name)
        if col is None:
            raise AppError(400, "INVALID_SORT", f"Campo de orden no permitido: {name}")
        order.append(col.desc() if desc else col.asc())
    order.append(tiebreak.asc())
    ordered: Select[Any] = stmt.order_by(*order)
    return ordered


def escape_like(q: str) -> str:
    return re.sub(r"([\\%_])", r"\\\1", q)


def ilike_any(q: str, *cols: Any) -> ColumnElement[bool]:
    pat = f"%{escape_like(q)}%"
    return _or(*[c.ilike(pat, escape="\\") for c in cols])


def _or(*conds: ColumnElement[bool]) -> ColumnElement[bool]:
    from sqlalchemy import or_

    return or_(*conds)


def paginate(db: Session, stmt: Any, params: ListParams, *, scalars: bool = True) -> tuple[list[Any], int]:
    """Ejecuta `stmt` (ya filtrado y ordenado) paginado y su recuento total."""
    total = db.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one()
    paged = stmt.limit(params.page_size).offset(params.offset)
    res = db.execute(paged)
    rows = list(res.scalars().unique().all()) if scalars else list(res.all())
    return rows, int(total)
