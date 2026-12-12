"""Sesion de servidor, CSRF y autorizacion RBAC (ADR-006, ADR-008, arquitectura 7).

- Token de sesion opaco (256 bits) en cookie HttpOnly; en la BD solo su SHA-256.
- CSRF por doble envio: cookie `erp_csrf` + cabecera `X-CSRF-Token`; el valor es un HMAC del token de
  sesion, asi tambien queda ligado a la sesion.
- `require("modulo.recurso.accion")`: dependencia que comprueba el permiso en CADA endpoint.
"""

import hashlib
import hmac
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from erp.config import get_settings
from erp.modules.core.demo import is_demo_email
from erp.modules.core.models import (
    Company,
    CompanySettings,
    Membership,
    MembershipRole,
    RolePermission,
    User,
    UserSession,
)
from erp.shared.clock import utcnow
from erp.shared.context import RequestContext, set_ctx
from erp.shared.db import get_db
from erp.shared.errors import AppError, forbidden, unauthorized
from erp.shared.rate_limit import client_ip, valid_ip

SESSION_COOKIE = "erp_session"
CSRF_COOKIE = "erp_csrf"
CSRF_HEADER = "x-csrf-token"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
TOUCH_INTERVAL = timedelta(minutes=1)
# Unica escritura permitida a una sesion demo: cerrar la sesion.
DEMO_ALLOWED_WRITE_SUFFIXES = ("/auth/logout",)

DbSession = Annotated[Session, Depends(get_db, scope="function")]


def new_token() -> str:
    return secrets.token_urlsafe(32)  # 256 bits


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def csrf_for(session_token: str) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, b"csrf:" + session_token.encode(), hashlib.sha256).hexdigest()


@dataclass
class Principal:
    user: User
    session: UserSession
    company_id: uuid.UUID | None
    membership_id: uuid.UUID | None
    permissions: frozenset[str]
    db: Session
    is_demo: bool = False

    def has(self, code: str) -> bool:
        return code in self.permissions

    @property
    def active_company(self) -> uuid.UUID:
        if self.company_id is None:
            raise forbidden("COMPANY_NOT_ALLOWED", "No hay empresa activa")
        return self.company_id


def idle_minutes_for(db: Session, company_id: uuid.UUID | None) -> int:
    default = get_settings().session_idle_minutes
    if company_id is None:
        return default
    v = db.execute(
        select(CompanySettings.session_idle_minutes)
        .where(CompanySettings.company_id == company_id)
        .execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    return int(v) if v else default


def effective_permissions(db: Session, membership_id: uuid.UUID) -> frozenset[str]:
    rows = db.execute(
        select(RolePermission.permission_code)
        .join(MembershipRole, MembershipRole.role_id == RolePermission.role_id)
        .where(MembershipRole.membership_id == membership_id)
        .distinct()
        .execution_options(skip_tenant=True)
    ).scalars()
    return frozenset(rows)


def set_session_cookies(response: Response, session_token: str, max_age: int) -> None:
    secure = get_settings().cookie_secure
    response.set_cookie(
        SESSION_COOKIE, session_token, max_age=max_age, httponly=True, secure=secure, samesite="lax", path="/api"
    )
    response.set_cookie(
        CSRF_COOKIE, csrf_for(session_token), max_age=max_age, httponly=False, secure=secure, samesite="lax", path="/"
    )


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/api")
    response.delete_cookie(CSRF_COOKIE, path="/")


def _check_csrf(request: Request, session_token: str) -> None:
    if request.method not in UNSAFE_METHODS:
        return
    header = request.headers.get(CSRF_HEADER, "")
    cookie = request.cookies.get(CSRF_COOKIE, "")
    expected = csrf_for(session_token)
    if not (header and hmac.compare_digest(header, expected) and hmac.compare_digest(cookie, expected)):
        raise AppError(403, "CSRF_FAILED", "Falta o no es valido el token CSRF")


def load_principal(request: Request, db: Session, *, check_csrf: bool = True) -> Principal:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise unauthorized("NOT_AUTHENTICATED")
    now = utcnow()
    sess = db.execute(
        select(UserSession).where(UserSession.token_hash == hash_token(token)).execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    if sess is None:
        raise unauthorized("NOT_AUTHENTICATED")
    if sess.revoked_at is not None or sess.expires_at <= now or sess.absolute_expires_at <= now:
        raise unauthorized("SESSION_EXPIRED", "La sesion ha caducado")
    user = db.execute(
        select(User).where(User.id == sess.user_id).execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    if user is None or not user.is_active:
        raise unauthorized("SESSION_EXPIRED", "La sesion ha caducado")
    if check_csrf:
        _check_csrf(request, token)
    is_demo = is_demo_email(user.email)
    if is_demo and request.method not in SAFE_METHODS and not request.url.path.endswith(DEMO_ALLOWED_WRITE_SUFFIXES):
        # Defensa en profundidad: aunque el rol demo tuviera un permiso de escritura, ninguna escritura prospera.
        raise AppError(403, "DEMO_READ_ONLY", "La demostracion es de solo lectura")

    company_id = sess.active_company_id
    membership_id: uuid.UUID | None = None
    perms: frozenset[str] = frozenset()
    if company_id is not None:
        m = db.execute(
            select(Membership.id)
            .join(Company, Company.id == Membership.company_id)
            .where(
                Membership.company_id == company_id,
                Membership.user_id == user.id,
                Membership.is_active.is_(True),
                Company.is_active.is_(True),
            )
            .execution_options(skip_tenant=True)
        ).scalar_one_or_none()
        if m is None:
            raise forbidden("COMPANY_NOT_ALLOWED", "Ya no tienes acceso a la empresa activa")
        membership_id = m
        perms = effective_permissions(db, m)

    # Caducidad deslizante: como maximo una escritura por minuto.
    if now - sess.last_seen_at >= TOUCH_INTERVAL:
        idle = timedelta(minutes=idle_minutes_for(db, company_id))
        db.execute(
            update(UserSession)
            .where(UserSession.id == sess.id)
            .values(last_seen_at=now, expires_at=min(now + idle, sess.absolute_expires_at))
            .execution_options(skip_tenant=True)
        )
        sess.last_seen_at = now
        sess.expires_at = min(now + idle, sess.absolute_expires_at)

    rid = getattr(request.state, "request_id", None)
    ctx = RequestContext(
        user_id=user.id, company_id=company_id, request_id=rid, ip=valid_ip(client_ip(request)), permissions=perms
    )
    set_ctx(db, ctx)
    request.state.user_id = str(user.id)
    request.state.company_id = str(company_id) if company_id else None
    return Principal(user, sess, company_id, membership_id, perms, db, is_demo)


def current_principal(request: Request, db: DbSession) -> Principal:
    return load_principal(request, db)


def require(*codes: str) -> Callable[..., Principal]:
    """Dependencia que exige sesion valida y TODOS los permisos indicados (403 PERMISSION_DENIED)."""

    def dep(principal: Annotated[Principal, Depends(current_principal)]) -> Principal:
        missing = [c for c in codes if c not in principal.permissions]
        if missing:
            raise forbidden("PERMISSION_DENIED", "No tienes permiso para esta accion")
        return principal

    dep.erp_permissions = codes  # type: ignore[attr-defined]
    return dep


def require_any(*codes: str) -> Callable[..., Principal]:
    """Como require() pero basta con uno de los permisos."""

    def dep(principal: Annotated[Principal, Depends(current_principal)]) -> Principal:
        if not any(c in principal.permissions for c in codes):
            raise forbidden("PERMISSION_DENIED", "No tienes permiso para esta accion")
        return principal

    dep.erp_permissions = codes  # type: ignore[attr-defined]
    return dep


def authenticated() -> Callable[..., Principal]:
    """Cualquier usuario con sesion (sin permiso concreto); queda marcado explicitamente."""

    def dep(principal: Annotated[Principal, Depends(current_principal)]) -> Principal:
        return principal

    dep.erp_permissions = ()  # type: ignore[attr-defined]
    return dep


def public() -> None:
    """Marca una ruta publica (login, health...). El test de rutas exige este marcador o un permiso."""


public.erp_public = True  # type: ignore[attr-defined]

__all__ = [
    "DbSession",
    "Principal",
    "authenticated",
    "clear_session_cookies",
    "csrf_for",
    "current_principal",
    "datetime",
    "hash_token",
    "new_token",
    "public",
    "require",
    "require_any",
    "set_session_cookies",
]
