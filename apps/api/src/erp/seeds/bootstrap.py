"""Alta del primer administrador y su empresa en un entorno vacio (produccion incluida). Idempotente.

No hace commit: lo hace quien llama (`erp.cli create-admin`). Nunca registra ni devuelve la contrasena.
"""

import re
import secrets
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core import auth_service
from erp.modules.core.company_service import create_company
from erp.modules.core.models import Company, Membership, MembershipRole, Role, User
from erp.modules.core.schemas import CompanyCreate
from erp.seeds.reference import sync_reference_data
from erp.shared.context import RequestContext, set_ctx
from erp.shared.dbutil import flush_checked
from erp.shared.errors import AppError
from erp.shared.passwords import hash_password, validate_password

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass
class BootstrapResult:
    user_created: bool
    company_created: bool
    membership_added: bool
    reset_url: str | None  # solo si se creo el usuario sin contrasena

    @property
    def changed(self) -> bool:
        return self.user_created or self.company_created or self.membership_added


def create_admin(
    db: Session,
    *,
    email: str,
    name: str,
    company_legal_name: str,
    tax_id: str,
    password: str | None,
    base_currency: str = "EUR",
    trade_name: str | None = None,
) -> BootstrapResult:
    email = email.strip().lower()
    if not _EMAIL.match(email) or len(email) > 254:
        raise ValueError("Email no valido")
    sync_reference_data(db)  # permisos y monedas (la CLI no pasa por el arranque de la API)
    set_ctx(db, RequestContext(system=True))

    user: User | None = db.execute(
        select(User).where(User.email == email).execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    user_created = user is None
    reset_url: str | None = None
    if user is None:
        if password is not None:
            try:
                validate_password(password, field="password", email=email)
            except AppError as exc:
                raise ValueError("La contrasena no cumple la politica (minimo 10 caracteres, no comun)") from exc
            pw_hash = hash_password(password)
        else:
            pw_hash = hash_password(secrets.token_urlsafe(32))  # inutilizable: se entra con el enlace
        user = User(email=email, name=name, password_hash=pw_hash, is_active=True)
        db.add(user)
        flush_checked(db)
        set_ctx(db, RequestContext(system=True, user_id=user.id))
        if password is None:
            reset_url = auth_service.reset_url(auth_service.create_reset_token(db, user))

    company: Company | None = db.execute(
        select(Company).where(Company.tax_id == tax_id).execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    company_created = company is None
    membership_added = False
    if company is None:
        company = create_company(
            db,
            CompanyCreate(
                legal_name=company_legal_name, trade_name=trade_name, tax_id=tax_id, base_currency=base_currency
            ),
            user.id,
        )
        membership_added = True
    else:
        set_ctx(db, RequestContext(system=True, user_id=user.id, company_id=company.id))
        admin_role = db.execute(
            select(Role)
            .where(Role.company_id == company.id, Role.name == "Admin", Role.is_system.is_(True))
            .execution_options(skip_tenant=True)
        ).scalar_one()
        m = db.execute(
            select(Membership)
            .where(Membership.company_id == company.id, Membership.user_id == user.id)
            .execution_options(skip_tenant=True)
        ).scalar_one_or_none()
        if m is None:
            has_default = db.execute(
                select(Membership.id)
                .where(Membership.user_id == user.id, Membership.is_default.is_(True))
                .execution_options(skip_tenant=True)
            ).first()
            m = Membership(company_id=company.id, user_id=user.id, is_default=not has_default, is_active=True)
            db.add(m)
            db.flush()
            membership_added = True
        linked = db.execute(
            select(MembershipRole.role_id)
            .where(MembershipRole.membership_id == m.id, MembershipRole.role_id == admin_role.id)
            .execution_options(skip_tenant=True)
        ).first()
        if linked is None:
            db.add(MembershipRole(company_id=company.id, membership_id=m.id, role_id=admin_role.id))
            membership_added = True
        if not m.is_active:
            m.is_active = True
            membership_added = True
        flush_checked(db)
    return BootstrapResult(user_created, company_created, membership_added, reset_url)


__all__ = ["BootstrapResult", "create_admin"]
