"""Reglas de delegacion: nadie concede ni toca mas de lo que tiene (S1, S2 de la auditoria).

- `assert_can_grant`: no puedes conceder (ni retirar) permisos que no tienes.
- `require_dominates`: para operaciones que afectan a la cuenta en TODAS las empresas del usuario
  (restablecer contrasena, cambiar email, desactivar) el actor debe poder editar al usuario en cada
  una de sus empresas activas y tener permisos efectivos que incluyan los del objetivo.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core.models import Company, Membership, MembershipRole, RolePermission, User
from erp.shared.errors import AppError
from erp.shared.security import Principal, effective_permissions


def membership_permissions(db: Session, company_id: uuid.UUID, user_id: uuid.UUID) -> frozenset[str] | None:
    """Permisos efectivos de `user_id` en `company_id`, o None si no es miembro activo de una empresa activa."""
    mid = db.execute(
        select(Membership.id)
        .join(Company, Company.id == Membership.company_id)
        .where(
            Membership.company_id == company_id,
            Membership.user_id == user_id,
            Membership.is_active.is_(True),
            Company.is_active.is_(True),
        )
        .execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    return None if mid is None else effective_permissions(db, mid)


def actor_permissions_in(p: Principal, company_id: uuid.UUID) -> frozenset[str]:
    if company_id == p.company_id:
        return p.permissions
    return membership_permissions(p.db, company_id, p.user.id) or frozenset()


def assert_can_grant(actor_perms: frozenset[str], codes: Iterable[str]) -> None:
    missing = sorted(set(codes) - actor_perms)
    if missing:
        raise AppError(
            403,
            "CANNOT_GRANT",
            "No puedes conceder ni retirar permisos que tu no tienes",
            extra={"codes": missing[:20]},
        )


def role_permission_sets(db: Session, role_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, set[str]]:
    ids = set(role_ids)
    out: dict[uuid.UUID, set[str]] = {i: set() for i in ids}
    if not ids:
        return out
    rows = db.execute(
        select(RolePermission.role_id, RolePermission.permission_code)
        .where(RolePermission.role_id.in_(ids))
        .execution_options(skip_tenant=True)
    ).all()
    for rid, code in rows:
        out[rid].add(code)
    return out


def own_role_ids(p: Principal) -> set[uuid.UUID]:
    if p.membership_id is None:
        return set()
    return set(
        p.db.execute(
            select(MembershipRole.role_id)
            .where(MembershipRole.membership_id == p.membership_id)
            .execution_options(skip_tenant=True)
        ).scalars()
    )


def target_company_ids(db: Session, user_id: uuid.UUID) -> list[uuid.UUID]:
    """Empresas activas en las que el usuario tiene membresia activa."""
    return list(
        db.execute(
            select(Membership.company_id)
            .join(Company, Company.id == Membership.company_id)
            .where(Membership.user_id == user_id, Membership.is_active.is_(True), Company.is_active.is_(True))
            .execution_options(skip_tenant=True)
        ).scalars()
    )


def require_dominates(p: Principal, target: User) -> list[uuid.UUID]:
    """Comprueba que el actor domina a `target` en todas sus empresas activas; devuelve esas empresas.

    Sobre uno mismo no se exige nada (el usuario ya controla su cuenta).
    """
    companies = target_company_ids(p.db, target.id)
    if target.id == p.user.id:
        return companies
    mine_by = {cid: actor_permissions_in(p, cid) for cid in companies}
    if any("core.user.edit" not in mine for mine in mine_by.values()):
        raise AppError(
            403,
            "USER_IN_OTHER_COMPANY",
            "El usuario pertenece a otras empresas en las que no puedes gestionar usuarios",
        )
    for cid, mine in mine_by.items():
        theirs = membership_permissions(p.db, cid, target.id) or frozenset()
        if not theirs <= mine:
            raise AppError(
                403,
                "TARGET_MORE_PRIVILEGED",
                "El usuario tiene permisos que tu no tienes en alguna de sus empresas",
            )
    return companies


def role_codes_of(db: Session, role_id: uuid.UUID) -> set[str]:
    return set(
        db.execute(
            select(RolePermission.permission_code)
            .where(RolePermission.role_id == role_id)
            .execution_options(skip_tenant=True)
        ).scalars()
    )


__all__ = [
    "actor_permissions_in",
    "assert_can_grant",
    "membership_permissions",
    "own_role_ids",
    "require_dominates",
    "role_codes_of",
    "role_permission_sets",
    "target_company_ids",
]
