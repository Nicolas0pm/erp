"""Utilidades de acceso a datos: conflictos de BD -> errores HTTP, control de version, referencias de usuario."""

import uuid
from collections.abc import Iterable, Mapping
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from erp.modules.core.models import User
from erp.shared.errors import AppError, conflict, not_found, version_conflict
from erp.shared.schemas import UserRef

T = TypeVar("T")

UNIQUE_VIOLATION = "23505"
FK_VIOLATION = "23503"
RESTRICT_VIOLATION = "23001"
CHECK_VIOLATION = "23514"
EXCLUSION_VIOLATION = "23P01"


def _sqlstate(exc: IntegrityError) -> tuple[str | None, str | None]:
    orig = exc.orig
    state = getattr(orig, "sqlstate", None)
    diag = getattr(orig, "diag", None)
    return state, getattr(diag, "constraint_name", None)


def flush_checked(
    db: Session,
    overrides: Mapping[str, AppError] | None = None,
    *,
    fk_error: AppError | None = None,
    exclusion_error: AppError | None = None,
) -> None:
    """flush() dentro de un SAVEPOINT; traduce violaciones de restriccion a errores HTTP.

    `overrides`: nombre de restriccion/indice -> AppError especifico (p. ej. DUPLICATE_TAX_ID).
    """
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        state, name = _sqlstate(exc)
        if overrides and name is not None and name in overrides:
            raise overrides[name] from exc
        if state == UNIQUE_VIOLATION:
            raise conflict("DUPLICATE", "Ya existe un registro con esos datos") from exc
        if state in (FK_VIOLATION, RESTRICT_VIOLATION):
            raise (fk_error or conflict("HAS_DEPENDENCIES", "El registro tiene datos relacionados")) from exc
        if state == EXCLUSION_VIOLATION:
            raise (exclusion_error or conflict("DUPLICATE", "El registro se solapa con otro existente")) from exc
        if state == CHECK_VIOLATION:
            raise AppError(422, "VALIDATION_ERROR", "Los datos no cumplen una restriccion") from exc
        raise


def bump(obj: Any, attr: str = "name") -> None:
    """Fuerza un UPDATE (y por tanto `version`+1) cuando solo cambian filas hijas de la entidad."""
    flag_modified(obj, attr)


def check_version(obj: Any, version: int) -> None:
    if obj.version != version:
        raise version_conflict(obj.version)


def get_or_404(db: Session, model: type[T], id_: uuid.UUID, what: str = "Recurso") -> T:
    obj = db.get(model, id_)
    if obj is None:
        raise not_found(what)
    return obj


def user_refs(db: Session, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, UserRef]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.execute(select(User.id, User.name).where(User.id.in_(wanted)).execution_options(skip_tenant=True)).all()
    return {r.id: UserRef(id=r.id, name=r.name) for r in rows}
