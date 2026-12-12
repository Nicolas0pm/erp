"""Autenticacion: login, sesion, cambio de empresa, contrasenas y recuperacion (RF-NUC-001, 010)."""

import uuid
from datetime import timedelta

import structlog
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from erp.config import get_settings
from erp.modules.core.demo import DEMO_COMPANY_TAX_ID, DEMO_EMAIL, is_demo_email
from erp.modules.core.models import (
    Company,
    Membership,
    PasswordResetToken,
    User,
    UserSession,
)
from erp.modules.core.schemas import (
    ActiveCompanyOut,
    CompanyRef,
    MeOut,
    SessionInfo,
    UserBrief,
)
from erp.shared import audit
from erp.shared.clock import utcnow
from erp.shared.context import RequestContext, get_ctx, set_ctx
from erp.shared.errors import bad_request, forbidden, unauthorized, unprocessable
from erp.shared.passwords import hash_password, needs_rehash, validate_password, verify_password
from erp.shared.security import (
    Principal,
    effective_permissions,
    hash_token,
    idle_minutes_for,
    new_token,
)

log = structlog.get_logger()
RESET_TTL = timedelta(hours=1)
LOGO_URL = "/api/v1/companies/current/logo"


# ------------------------------------------------------------------ MeOut
def _active_memberships(db: Session, user_id: uuid.UUID) -> list[tuple[Membership, Company]]:
    rows = db.execute(
        select(Membership, Company)
        .join(Company, Company.id == Membership.company_id)
        .where(Membership.user_id == user_id, Membership.is_active.is_(True), Company.is_active.is_(True))
        .order_by(Company.legal_name, Company.id)
        .execution_options(skip_tenant=True)
    ).all()
    return [(m, c) for m, c in rows]


def build_me(db: Session, user: User, sess: UserSession, permissions: frozenset[str]) -> MeOut:
    memberships = _active_memberships(db, user.id)
    active = next((c for _, c in memberships if c.id == sess.active_company_id), None)
    active_out = None
    if active is not None:
        has_logo = db.execute(
            select(Company.logo_mime).where(Company.id == active.id).execution_options(skip_tenant=True)
        ).scalar_one_or_none()
        active_out = ActiveCompanyOut(
            id=active.id,
            name=active.trade_name or active.legal_name,
            base_currency=active.base_currency_code,
            locale=active.locale,
            timezone=active.timezone,
            date_format=active.date_format,
            logo_url=LOGO_URL if has_logo else None,
        )
    return MeOut(
        user=UserBrief(id=user.id, email=user.email, name=user.name, locale=user.locale),
        active_company=active_out,
        companies=[CompanyRef(id=c.id, name=c.trade_name or c.legal_name) for _, c in memberships],
        permissions=sorted(permissions),
        session=SessionInfo(
            idle_timeout_minutes=idle_minutes_for(db, sess.active_company_id),
            idle_expires_at=sess.expires_at,
            expires_at=sess.absolute_expires_at,
        ),
        is_demo=is_demo_email(user.email),
    )


def me_for(p: Principal) -> MeOut:
    return build_me(p.db, p.user, p.session, p.permissions)


# ------------------------------------------------------------------ login
def login(
    db: Session, email: str, password: str, *, ip: str | None, user_agent: str | None, request_id: str | None
) -> tuple[str, MeOut]:
    s = get_settings()
    now = utcnow()
    set_ctx(db, RequestContext(request_id=request_id, ip=ip))
    user = db.execute(select(User).where(User.email == email).execution_options(skip_tenant=True)).scalar_one_or_none()

    ok = verify_password(user.password_hash if user else None, password)  # siempre se paga el coste del hash
    if is_demo_email(email):
        ok = False  # el usuario demo solo entra por POST /auth/demo, nunca con contrasena
    locked = user is not None and user.locked_until is not None and user.locked_until > now
    if user is None or not user.is_active or locked or not ok:
        if locked:
            # Misma respuesta que una clave erronea: no se revela el bloqueo a quien ataca (S5).
            assert user is not None
            audit.record(db, "login_failed", "user", user.id, {"reason": "locked"}, user_id=user.id)
        elif user is not None and user.is_active:
            _register_failure(db, user, now)
        else:
            audit.record(db, "login_failed", "user", user.id if user else None, {"reason": "unknown_or_inactive"})
        db.commit()  # el contador y la auditoria deben persistir aunque la peticion falle
        raise unauthorized("INVALID_CREDENTIALS", "Email o contrasena incorrectos, o cuenta bloqueada temporalmente")

    # exito: contador a cero (UPDATE directo: no incrementa `version` ni genera ruido de auditoria)
    new_hash = hash_password(password) if needs_rehash(user.password_hash) else None
    values: dict[str, object] = {"failed_login_count": 0, "locked_until": None, "last_login_at": now}
    if new_hash:
        values["password_hash"] = new_hash
    db.execute(update(User).where(User.id == user.id).values(**values).execution_options(synchronize_session=False))

    memberships = _active_memberships(db, user.id)
    chosen = next((c for m, c in memberships if m.is_default), memberships[0][1] if memberships else None)
    company_id = chosen.id if chosen else None
    token = new_token()
    idle = timedelta(minutes=idle_minutes_for(db, company_id))
    absolute = now + timedelta(hours=s.session_absolute_hours)
    sess = UserSession(
        token_hash=hash_token(token),
        user_id=user.id,
        active_company_id=company_id,
        created_at=now,
        last_seen_at=now,
        expires_at=min(now + idle, absolute),
        absolute_expires_at=absolute,
        ip=ip,
        user_agent=(user_agent or "")[:300] or None,
    )
    db.add(sess)
    db.flush()
    set_ctx(db, RequestContext(user_id=user.id, company_id=company_id, request_id=request_id, ip=ip))
    audit.record(db, "login", "user", user.id, company_id=company_id, user_id=user.id)
    perms: frozenset[str] = frozenset()
    if company_id is not None:
        mid = next(m.id for m, c in memberships if c.id == company_id)
        perms = effective_permissions(db, mid)
    db.refresh(user)
    return token, build_me(db, user, sess, perms)


class DemoNotReady(Exception):
    """La empresa o el usuario demo aun no existen (el seed sigue en marcha o no se ha ejecutado)."""


def login_demo(
    db: Session, *, ip: str | None, user_agent: str | None, request_id: str | None
) -> tuple[str, MeOut, int]:
    """Sesion para el usuario demo sin credenciales (solo si DEMO_ENABLED; lo comprueba el endpoint).

    Devuelve (token, MeOut, max_age en segundos). Caduca a las `demo_session_hours` (absoluta) y solo ve la empresa demo.
    """
    s = get_settings()
    now = utcnow()
    set_ctx(db, RequestContext(request_id=request_id, ip=ip))
    user = db.execute(
        select(User).where(User.email == DEMO_EMAIL, User.is_active.is_(True)).execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    company = db.execute(
        select(Company)
        .where(Company.tax_id == DEMO_COMPANY_TAX_ID, Company.is_active.is_(True))
        .execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    member = (
        db.execute(
            select(Membership)
            .where(
                Membership.user_id == user.id,
                Membership.company_id == company.id,
                Membership.is_active.is_(True),
            )
            .execution_options(skip_tenant=True)
        ).scalar_one_or_none()
        if user is not None and company is not None
        else None
    )
    if user is None or company is None or member is None:
        raise DemoNotReady
    # Higiene: las sesiones demo caducadas hace mas de un dia no se conservan (el endpoint es publico).
    db.execute(
        delete(UserSession)
        .where(UserSession.user_id == user.id, UserSession.absolute_expires_at < now - timedelta(days=1))
        .execution_options(synchronize_session=False, skip_tenant=True)
    )
    token = new_token()
    max_age = s.demo_session_hours * 3600
    absolute = now + timedelta(seconds=max_age)
    idle = timedelta(minutes=idle_minutes_for(db, company.id))
    sess = UserSession(
        token_hash=hash_token(token),
        user_id=user.id,
        active_company_id=company.id,
        created_at=now,
        last_seen_at=now,
        expires_at=min(now + idle, absolute),
        absolute_expires_at=absolute,
        ip=ip,
        user_agent=(user_agent or "")[:300] or None,
    )
    db.add(sess)
    db.flush()
    set_ctx(db, RequestContext(user_id=user.id, company_id=company.id, request_id=request_id, ip=ip))
    log.info("demo_session_started", ip=ip)  # sin fila de auditoria: el endpoint es publico y no debe llenar la BD
    return token, build_me(db, user, sess, effective_permissions(db, member.id)), max_age


def _register_failure(db: Session, user: User, now: object) -> None:
    s = get_settings()
    from datetime import datetime

    assert isinstance(now, datetime)
    count = db.execute(
        update(User)
        .where(User.id == user.id)
        .values(failed_login_count=User.failed_login_count + 1)
        .returning(User.failed_login_count)
        .execution_options(synchronize_session=False)
    ).scalar_one()
    audit.record(db, "login_failed", "user", user.id, {"reason": "bad_password"}, user_id=user.id)
    if count >= s.login_max_attempts:
        until = now + timedelta(minutes=s.login_lock_minutes)
        db.execute(
            update(User)
            .where(User.id == user.id)
            .values(locked_until=until, failed_login_count=0)
            .execution_options(synchronize_session=False)
        )
        audit.record(db, "account_locked", "user", user.id, {"locked_until": until.isoformat()}, user_id=user.id)


# ------------------------------------------------------------------ sesion
def revoke_sessions(db: Session, user_id: uuid.UUID, *, except_session: uuid.UUID | None = None) -> None:
    q = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if except_session:
        q = q.where(UserSession.id != except_session)
    db.execute(q.values(revoked_at=utcnow()).execution_options(synchronize_session=False, skip_tenant=True))


def logout(p: Principal) -> None:
    p.session.revoked_at = utcnow()
    audit.record(p.db, "logout", "user", p.user.id)


def switch_company(p: Principal, company_id: uuid.UUID) -> MeOut:
    db = p.db
    if p.is_demo:
        raise forbidden("DEMO_READ_ONLY", "La demostracion es de solo lectura")
    allowed = {c.id: m for m, c in _active_memberships(db, p.user.id)}
    m = allowed.get(company_id)
    if m is None:
        raise forbidden("COMPANY_NOT_ALLOWED", "No tienes acceso a esa empresa")
    now = utcnow()
    idle = timedelta(minutes=idle_minutes_for(db, company_id))
    p.session.active_company_id = company_id
    p.session.expires_at = min(now + idle, p.session.absolute_expires_at)
    p.session.last_seen_at = now
    perms = effective_permissions(db, m.id)
    audit.record(db, "switch_company", "user", p.user.id, {"company_id": str(company_id)}, company_id=company_id)
    return build_me(db, p.user, p.session, perms)


# ------------------------------------------------------------------ contrasenas
def change_password(p: Principal, current: str, new: str) -> None:
    if p.is_demo:
        raise forbidden("DEMO_READ_ONLY", "La demostracion es de solo lectura")
    if not verify_password(p.user.password_hash, current):
        raise unprocessable("current_password", "WRONG_PASSWORD", "La contrasena actual no es correcta")
    validate_password(new, email=p.user.email)
    p.user.password_hash = hash_password(new)
    revoke_sessions(p.db, p.user.id, except_session=p.session.id)
    audit.record(p.db, "password_change", "user", p.user.id)


def create_reset_token(db: Session, user: User) -> str:
    token = new_token()
    now = utcnow()
    db.add(
        PasswordResetToken(token_hash=hash_token(token), user_id=user.id, created_at=now, expires_at=now + RESET_TTL)
    )
    return token


def reset_url(token: str) -> str:
    s = get_settings()
    return f"{s.app_base_url.rstrip('/')}{s.password_reset_path}?token={token}"


def forgot_password(db: Session, email: str) -> tuple[str, str] | None:
    """Devuelve (email, enlace) si hay que enviar correo; el endpoint responde 202 en cualquier caso."""
    if is_demo_email(email):
        return None
    user = db.execute(
        select(User).where(User.email == email, User.is_active.is_(True)).execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    if user is None:
        return None
    token = create_reset_token(db, user)
    set_ctx(db, RequestContext(user_id=None))
    audit.record(db, "password_reset_requested", "user", user.id, user_id=user.id)
    return user.email, reset_url(token)


def reset_password(db: Session, token: str, new_password: str) -> None:
    now = utcnow()
    row = db.execute(
        select(PasswordResetToken)
        .where(PasswordResetToken.token_hash == hash_token(token))
        .with_for_update()
        .execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= now:
        raise bad_request("TOKEN_INVALID_OR_EXPIRED", "El enlace no es valido o ha caducado")
    user = db.execute(select(User).where(User.id == row.user_id).execution_options(skip_tenant=True)).scalar_one()
    if not user.is_active:
        raise bad_request("TOKEN_INVALID_OR_EXPIRED", "El enlace no es valido o ha caducado")
    validate_password(new_password, email=user.email)
    set_ctx(db, get_ctx(db) or RequestContext())
    user.password_hash = hash_password(new_password)
    row.used_at = now
    db.execute(
        update(User)
        .where(User.id == user.id)
        .values(failed_login_count=0, locked_until=None)
        .execution_options(synchronize_session=False)
    )
    revoke_sessions(db, user.id)
    audit.record(db, "password_reset", "user", user.id, user_id=user.id)
