"""Roles y permisos por empresa (RF-NUC-003, ADR-008)."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.core import authz
from erp.modules.core.models import MembershipRole, Permission, Role, RolePermission
from erp.modules.core.schemas import PermissionOut, RoleCreate, RoleOut, RoleUpdate
from erp.shared import audit
from erp.shared.dbutil import check_version, flush_checked
from erp.shared.errors import AppError, conflict, not_found, unprocessable
from erp.shared.security import Principal


def list_permissions(db: Session) -> list[PermissionOut]:
    rows = db.execute(select(Permission).order_by(Permission.module, Permission.resource, Permission.code)).scalars()
    return [
        PermissionOut(module=r.module, resource=r.resource, action=r.action, code=r.code, label_key=r.label_key)
        for r in rows
    ]


def _counts(db: Session, role_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not role_ids:
        return {}
    rows = db.execute(
        select(MembershipRole.role_id, func.count())
        .where(MembershipRole.role_id.in_(role_ids))
        .group_by(MembershipRole.role_id)
    ).all()
    return {rid: n for rid, n in rows}


def _out(roles: list[Role], counts: dict[uuid.UUID, int]) -> list[RoleOut]:
    return [
        RoleOut(
            id=r.id, name=r.name, description=r.description, is_system=r.is_system,
            permission_codes=r.permission_codes, user_count=counts.get(r.id, 0), version=r.version,
        )
        for r in roles
    ]  # fmt: skip


def list_roles(db: Session) -> list[RoleOut]:
    roles = list(db.execute(select(Role).options(selectinload(Role.permission_links)).order_by(Role.name)).scalars())
    return _out(roles, _counts(db, [r.id for r in roles]))


def _load(db: Session, role_id: uuid.UUID) -> Role:
    role = db.execute(
        select(Role).where(Role.id == role_id).options(selectinload(Role.permission_links))
    ).scalar_one_or_none()
    if role is None:
        raise not_found("Rol")
    return role


def get_role(db: Session, role_id: uuid.UUID) -> RoleOut:
    role = _load(db, role_id)
    return _out([role], _counts(db, [role.id]))[0]


def _validate_codes(db: Session, codes: list[str]) -> set[str]:
    wanted = set(codes)
    known = set(db.execute(select(Permission.code).where(Permission.code.in_(wanted))).scalars()) if wanted else set()
    unknown = sorted(wanted - known)
    if unknown:
        raise unprocessable("permission_codes", "UNKNOWN_PERMISSION", "Hay permisos que no existen", codes=unknown[:20])
    return wanted


def create_role(p: Principal, data: RoleCreate) -> RoleOut:
    db = p.db
    codes = _validate_codes(db, data.permission_codes)
    if data.copy_from_role_id:
        src = _load(db, data.copy_from_role_id)
        codes |= set(src.permission_codes)
    authz.assert_can_grant(p.permissions, codes)  # no se concede lo que no se tiene (tambien al copiar)
    role = Role(name=data.name, description=data.description, is_system=False)
    role.permission_links = [RolePermission(company_id=p.active_company, permission_code=c) for c in sorted(codes)]
    db.add(role)
    flush_checked(db, fk_error=unprocessable("permission_codes", "UNKNOWN_PERMISSION"))
    audit.record(db, "permission_change", "role", role.id, {"permissions": [[], sorted(codes)]})
    return _out([role], {})[0]


def update_role(p: Principal, role_id: uuid.UUID, data: RoleUpdate) -> RoleOut:
    db = p.db
    role = _load(db, role_id)
    check_version(role, data.version)
    if role.id in authz.own_role_ids(p):
        raise AppError(403, "CANNOT_EDIT_OWN_ROLES", "No puedes editar un rol que tienes asignado")
    if role.is_system and (data.permission_codes is not None or data.name is not None):
        raise conflict("SYSTEM_ROLE_READONLY", "Los roles de sistema no se modifican: crea una copia")
    if data.name is not None:
        role.name = data.name
    if data.description is not None:
        role.description = data.description
    if data.permission_codes is not None:
        new = _validate_codes(db, data.permission_codes)
        old = set(role.permission_codes)
        authz.assert_can_grant(p.permissions, new - old)
        if new != old:
            for link in list(role.permission_links):
                if link.permission_code not in new:
                    role.permission_links.remove(link)
            for c in sorted(new - old):
                role.permission_links.append(RolePermission(company_id=role.company_id, permission_code=c))
            audit.record(
                db, "permission_change", "role", role.id,
                {"added": sorted(new - old), "removed": sorted(old - new)},
            )  # fmt: skip
    flush_checked(db)
    db.refresh(role, ["permission_links"])
    return _out([role], _counts(db, [role.id]))[0]


def delete_role(p: Principal, role_id: uuid.UUID) -> None:
    db = p.db
    role = _load(db, role_id)
    if role.is_system:
        raise conflict("SYSTEM_ROLE_READONLY", "Los roles de sistema no se pueden borrar")
    if _counts(db, [role.id]).get(role.id):
        raise conflict("HAS_DEPENDENCIES", "El rol esta asignado a usuarios")
    db.delete(role)
    flush_checked(db)
