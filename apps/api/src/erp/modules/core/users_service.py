"""Usuarios, asignacion de roles por empresa y recuperacion por el admin (RF-NUC-002, 003)."""

import secrets
import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import Select, exists, func, select
from sqlalchemy.orm import Session

from erp.config import get_settings
from erp.modules.core import auth_service, authz
from erp.modules.core.demo import is_demo_email
from erp.modules.core.models import AuditLog, Company, Membership, MembershipRole, Role, User
from erp.modules.core.schemas import (
    AssignmentIn,
    AssignmentOut,
    PasswordResetLinkOut,
    RoleBrief,
    UserCreate,
    UserOut,
    UserUpdate,
)
from erp.shared import audit
from erp.shared.dbutil import check_version, flush_checked
from erp.shared.errors import conflict, forbidden, not_found, unprocessable
from erp.shared.mailer import send_mail
from erp.shared.pagination import ListParams, apply_sort, ilike_any, paginate
from erp.shared.passwords import hash_password, validate_password
from erp.shared.security import Principal
from erp.shared.tenancy import cross_tenant_writes

SORTABLE = {"name": User.name, "email": User.email, "created_at": User.created_at, "last_login_at": User.last_login_at}


# ------------------------------------------------------------------ salida
def to_out(db: Session, users: list[User], viewer_user_id: uuid.UUID) -> list[UserOut]:
    """UserOut con asignaciones; solo se muestran las empresas en las que tambien participa quien consulta."""
    if not users:
        return []
    ids = [u.id for u in users]
    viewer_companies = set(
        db.execute(
            select(Membership.company_id)
            .where(Membership.user_id == viewer_user_id, Membership.is_active.is_(True))
            .execution_options(skip_tenant=True)
        ).scalars()
    )
    rows = db.execute(
        select(Membership, Company.legal_name, Company.trade_name)
        .join(Company, Company.id == Membership.company_id)
        .where(Membership.user_id.in_(ids), Membership.company_id.in_(viewer_companies))
        .order_by(Company.legal_name)
        .execution_options(skip_tenant=True)
    ).all()
    role_rows = db.execute(
        select(MembershipRole.membership_id, Role.id, Role.name)
        .join(Role, Role.id == MembershipRole.role_id)
        .where(MembershipRole.membership_id.in_([m.id for m, _, _ in rows]))
        .order_by(Role.name)
        .execution_options(skip_tenant=True)
    ).all()
    roles_by_m: dict[uuid.UUID, list[RoleBrief]] = defaultdict(list)
    for mid, rid, rname in role_rows:
        roles_by_m[mid].append(RoleBrief(id=rid, name=rname))
    assigns: dict[uuid.UUID, list[AssignmentOut]] = defaultdict(list)
    for m, legal, trade in rows:
        assigns[m.user_id].append(
            AssignmentOut(
                company_id=m.company_id, company_name=trade or legal, roles=roles_by_m[m.id], is_default=m.is_default
            )
        )
    return [
        UserOut(
            id=u.id, email=u.email, name=u.name, is_active=u.is_active, locked_until=u.locked_until,
            last_login_at=u.last_login_at, assignments=assigns.get(u.id, []), version=u.version,
        )
        for u in users
    ]  # fmt: skip


# ------------------------------------------------------------------ consultas
def _members_stmt(p: Principal) -> Select[Any]:
    return select(User).join(Membership, Membership.user_id == User.id).where(Membership.company_id == p.active_company)


def list_users_stmt(p: Principal, params: ListParams, is_active: bool | None, role_id: uuid.UUID | None) -> Select[Any]:
    stmt = _members_stmt(p)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if role_id is not None:
        stmt = stmt.where(
            exists().where(MembershipRole.membership_id == Membership.id, MembershipRole.role_id == role_id)
        )
    if params.q:
        stmt = stmt.where(ilike_any(params.q, User.name, User.email))
    return apply_sort(stmt, params, SORTABLE, ["name"], User.id)


def list_users(
    p: Principal, params: ListParams, is_active: bool | None, role_id: uuid.UUID | None
) -> tuple[list[UserOut], int]:
    rows, total = paginate(p.db, list_users_stmt(p, params, is_active, role_id), params)
    return to_out(p.db, rows, p.user.id), total


def get_member(p: Principal, user_id: uuid.UUID) -> User:
    """Usuario de la empresa activa o 404 (no se revela la existencia en otras empresas)."""
    u: User | None = p.db.execute(_members_stmt(p).where(User.id == user_id)).scalar_one_or_none()
    if u is None:
        raise not_found("Usuario")
    return u


def get_user(p: Principal, user_id: uuid.UUID) -> UserOut:
    return to_out(p.db, [get_member(p, user_id)], p.user.id)[0]


# ------------------------------------------------------------------ asignaciones
def _actor_can_manage(p: Principal, company_id: uuid.UUID) -> frozenset[str]:
    """Solo se asignan roles en empresas donde el actor es miembro y tiene core.role.edit. Devuelve sus permisos ahi."""
    if company_id == p.company_id:
        if not p.has("core.role.edit"):
            raise forbidden()
        return p.permissions
    perms = authz.membership_permissions(p.db, company_id, p.user.id)
    if perms is None or "core.role.edit" not in perms:
        raise forbidden("COMPANY_NOT_ALLOWED", "No puedes asignar roles en esa empresa")
    return perms


def _apply_company(p: Principal, user: User, a: AssignmentIn, actor_perms: frozenset[str]) -> None:
    db = p.db
    roles = (
        db.execute(
            select(Role)
            .where(Role.id.in_(a.role_ids), Role.company_id == a.company_id)
            .execution_options(skip_tenant=True)
        )
        .scalars()
        .all()
        if a.role_ids
        else []
    )
    if len(roles) != len(set(a.role_ids)):
        raise unprocessable("assignments.role_ids", "ROLE_NOT_IN_COMPANY", "Algun rol no pertenece a la empresa")

    m = db.execute(
        select(Membership)
        .where(Membership.company_id == a.company_id, Membership.user_id == user.id)
        .execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    current_links: dict[uuid.UUID, MembershipRole] = {}
    if m is not None:
        current_links = {
            link.role_id: link
            for link in db.execute(
                select(MembershipRole).where(MembershipRole.membership_id == m.id).execution_options(skip_tenant=True)
            ).scalars()
        }
    wanted = {r.id for r in roles}
    # No se concede ni se retira un rol cuyos permisos el actor no tiene.
    changed = wanted ^ set(current_links)
    for perms in authz.role_permission_sets(db, changed).values():
        authz.assert_can_grant(actor_perms, perms)

    with cross_tenant_writes(db):  # el actor ya se ha validado contra la empresa destino
        if m is None:
            m = Membership(company_id=a.company_id, user_id=user.id, is_default=False, is_active=True)
            m.user = user
            db.add(m)
        m.is_active = True
        db.flush()
        for rid, link in current_links.items():
            if rid not in wanted:
                db.delete(link)
        for rid in wanted - set(current_links):
            db.add(MembershipRole(company_id=a.company_id, membership_id=m.id, role_id=rid))
        db.flush()
    if set(current_links) != wanted:
        audit.record(
            db, "permission_change", "membership", m.id,
            {"role_ids": [sorted(map(str, current_links)), sorted(map(str, wanted))]},
            company_id=a.company_id, parent=("user", user.id),
        )  # fmt: skip


def apply_assignments(p: Principal, user: User, assignments: list[AssignmentIn]) -> None:
    """Fija membresias y roles de `user` en las empresas indicadas (reemplazo por empresa)."""
    db = p.db
    if is_demo_email(user.email):
        raise forbidden("PERMISSION_DENIED", "El usuario demo no admite cambios de empresas ni roles")
    if len({a.company_id for a in assignments}) != len(assignments):
        raise unprocessable("assignments", "DUPLICATE_COMPANY")
    for a in assignments:
        _apply_company(p, user, a, _actor_can_manage(p, a.company_id))

    # Predeterminada: a lo sumo una por usuario (indice unico parcial)
    chosen = next((a.company_id for a in assignments if a.is_default), None)
    all_m = (
        db.execute(select(Membership).where(Membership.user_id == user.id).execution_options(skip_tenant=True))
        .scalars()
        .all()
    )
    if chosen is None and not any(m.is_default for m in all_m) and assignments:
        chosen = assignments[0].company_id
    if chosen is not None:
        for m in all_m:
            if m.is_default and m.company_id != chosen:
                m.is_default = False
        db.flush()
        for m in all_m:
            if m.company_id == chosen:
                m.is_default = True
    flush_checked(db)


# ------------------------------------------------------------------ operaciones
def _audit_other_companies(
    p: Principal, user: User, companies: list[uuid.UUID], action: str, changes: dict[str, Any] | None = None
) -> None:
    """Deja rastro tambien en las demas empresas del usuario (la de la peticion ya se audita ella sola)."""
    for cid in companies:
        if cid != p.company_id:
            audit.record(p.db, action, "user", user.id, changes, company_id=cid)


def create_user(p: Principal, data: UserCreate) -> UserOut:
    db = p.db
    if is_demo_email(data.email):
        raise conflict("DUPLICATE", "Ya existe un usuario con ese email")  # reservado: no se crea ni se asigna
    existing: User | None = db.execute(
        select(User).where(User.email == data.email).execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    if existing is not None:
        in_mine = db.execute(
            select(Membership.id).where(Membership.user_id == existing.id, Membership.company_id == p.active_company)
        ).first()
        if in_mine:
            raise conflict("DUPLICATE", "Ya existe un usuario con ese email")
        # El email existe en otra empresa: no se revela. Se anade la membresia con los roles pedidos (si el actor
        # puede concederlos) y se responde igual que en un alta nueva, sin tocar la clave ni el nombre del usuario.
        apply_assignments(p, existing, data.assignments)
        audit.record(db, "membership_added", "user", existing.id, {"by": "create_user"})
        out = to_out(db, [existing], p.user.id)[0]
        return out.model_copy(update={"name": data.name})
    if data.password is not None:
        validate_password(data.password, field="password", email=data.email)
        pw_hash = hash_password(data.password)
    else:
        # Sin contrasena: hash de una clave aleatoria imposible de adivinar; el admin genera el enlace de alta.
        pw_hash = hash_password(secrets.token_urlsafe(32))
    user = User(email=data.email, name=data.name, password_hash=pw_hash, is_active=True)
    db.add(user)
    flush_checked(db)
    apply_assignments(p, user, data.assignments)
    return to_out(db, [user], p.user.id)[0]


def update_user(p: Principal, user_id: uuid.UUID, data: UserUpdate) -> UserOut:
    user = get_member(p, user_id)
    check_version(user, data.version)
    if data.name is not None:
        user.name = data.name
    old_email = user.email
    other_companies: list[uuid.UUID] = []
    if data.email is not None and data.email != user.email:
        if is_demo_email(data.email) or is_demo_email(user.email):
            raise conflict("DUPLICATE", "Ya existe un usuario con ese email")
        other_companies = authz.require_dominates(p, user)  # cambiar el email es tomar la cuenta (reset por correo)
        if p.db.execute(
            select(User.id).where(User.email == data.email, User.id != user.id).execution_options(skip_tenant=True)
        ).first():
            raise conflict("DUPLICATE", "Ya existe un usuario con ese email")
        user.email = data.email
    if data.locale is not None:
        user.locale = data.locale
    flush_checked(p.db)
    if other_companies:
        _audit_other_companies(p, user, other_companies, "email_changed", {"email": [old_email, user.email]})
    return to_out(p.db, [user], p.user.id)[0]


def set_active(p: Principal, user_id: uuid.UUID, version: int, active: bool) -> UserOut:
    user = get_member(p, user_id)
    check_version(user, version)
    if not active and user.id == p.user.id:
        raise conflict("CANNOT_DEACTIVATE_SELF", "No puedes desactivarte a ti mismo")
    companies = authz.require_dominates(p, user)  # is_active es global: afecta a todas sus empresas
    user.is_active = active
    flush_checked(p.db)
    _audit_other_companies(p, user, companies, "user_deactivated" if not active else "user_activated")
    if not active:
        auth_service.revoke_sessions(p.db, user.id)  # invalida todas sus sesiones
    return to_out(p.db, [user], p.user.id)[0]


def unlock(p: Principal, user_id: uuid.UUID) -> None:
    from sqlalchemy import update

    user = get_member(p, user_id)
    p.db.execute(
        update(User)
        .where(User.id == user.id)
        .values(failed_login_count=0, locked_until=None)
        .execution_options(synchronize_session=False)
    )
    audit.record(p.db, "unlock", "user", user.id)


def delete_user(p: Principal, user_id: uuid.UUID) -> None:
    db = p.db
    user = get_member(p, user_id)
    other = db.execute(
        select(func.count())
        .select_from(Membership)
        .where(Membership.user_id == user.id, Membership.company_id != p.active_company)
        .execution_options(skip_tenant=True)
    ).scalar_one()
    history = db.execute(
        select(func.count()).select_from(AuditLog).where(AuditLog.user_id == user.id, AuditLog.action != "create")
    ).scalar_one()
    if other or history or user.id == p.user.id:
        raise conflict("HAS_DEPENDENCIES", "El usuario tiene historial: solo se puede desactivar")
    for m in db.execute(select(Membership).where(Membership.user_id == user.id)).scalars():
        db.delete(m)
    db.flush()
    db.delete(user)
    flush_checked(db, fk_error=conflict("HAS_DEPENDENCIES", "El usuario tiene historial: solo se puede desactivar"))


def request_password_reset(
    p: Principal, user_id: uuid.UUID, send_email: bool, background: list[tuple[str, str]]
) -> PasswordResetLinkOut:
    smtp = get_settings().smtp_enabled
    if send_email and not smtp:
        raise conflict("SMTP_NOT_CONFIGURED", "No hay servidor de correo configurado")
    user = get_member(p, user_id)
    companies = authz.require_dominates(p, user)  # el enlace permite tomar la cuenta en todas sus empresas
    # Con SMTP el enlace solo viaja por correo al propio usuario: el admin nunca lo ve.
    by_email = smtp
    token = auth_service.create_reset_token(p.db, user)
    url = auth_service.reset_url(token)
    changes = {"by_admin": True, "delivery": "email" if by_email else "link"}
    audit.record(p.db, "password_reset_requested", "user", user.id, changes)
    _audit_other_companies(p, user, companies, "password_reset_requested", changes)
    if by_email:
        background.append((user.email, url))
        return PasswordResetLinkOut(reset_url=None)
    return PasswordResetLinkOut(reset_url=url)


def send_reset_email(to: str, url: str) -> None:
    send_mail(to, "Restablecer contrasena", f"Usa este enlace (caduca en 1 hora):\n{url}\n")


def set_company_roles(p: Principal, user_id: uuid.UUID, assignments: list[AssignmentIn]) -> UserOut:
    user = get_member(p, user_id)
    apply_assignments(p, user, assignments)
    return to_out(p.db, [user], p.user.id)[0]
