"""Modelos del nucleo (docs/06-modelo-datos.md §4, db/schema.sql). Solo uso interno del modulo."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    ForeignKey,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import DateTime

from erp.shared.db import (
    Auditable,
    Base,
    IdMixin,
    StampMixin,
    TenantMixin,
    VersionedMixin,
)
from erp.shared.ids import uuid7


class Currency(Base):
    __tablename__ = "currencies"
    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    symbol: Mapped[str] = mapped_column(Text)
    decimals: Mapped[int] = mapped_column(SmallInteger, default=2)


class User(IdMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "users"
    __entity_type__ = "user"
    __audit_masked__ = frozenset({"password_hash"})

    email: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locale: Mapped[str] = mapped_column(Text, default="es-ES")

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="user", lazy="select", foreign_keys="Membership.user_id"
    )


class Company(IdMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "companies"
    __entity_type__ = "company"
    __audit_masked__ = frozenset({"logo"})

    legal_name: Mapped[str] = mapped_column(Text)
    trade_name: Mapped[str | None] = mapped_column(Text)
    tax_id: Mapped[str] = mapped_column(Text)
    street: Mapped[str | None] = mapped_column(Text)
    street2: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    postal_code: Mapped[str | None] = mapped_column(Text)
    province: Mapped[str | None] = mapped_column(Text)
    country_code: Mapped[str | None] = mapped_column(String(2))
    email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    base_currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"))
    fiscal_year_start_month: Mapped[int] = mapped_column(SmallInteger, default=1)
    timezone: Mapped[str] = mapped_column(Text, default="Europe/Madrid")
    locale: Mapped[str] = mapped_column(Text, default="es-ES")
    date_format: Mapped[str] = mapped_column(Text, default="DD/MM/YYYY")
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    logo_mime: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CompanySettings(TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "company_settings"
    __entity_type__ = "company_settings"

    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id"), primary_key=True)
    default_prices_include_tax: Mapped[bool] = mapped_column(Boolean, default=False)
    tax_id_uniqueness: Mapped[str] = mapped_column(Text, default="warn")
    tax_rounding: Mapped[str] = mapped_column(Text, default="document")
    session_idle_minutes: Mapped[int] = mapped_column(Integer, default=30)
    default_warehouse_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    default_payment_term_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))


class Permission(Base):
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(Text, primary_key=True)
    module: Mapped[str] = mapped_column(Text)
    resource: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    label_key: Mapped[str] = mapped_column(Text)


class Role(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "roles"
    __entity_type__ = "role"

    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)

    permission_links: Mapped[list["RolePermission"]] = relationship(
        back_populates="role", cascade="all, delete-orphan", lazy="select"
    )

    @property
    def permission_codes(self) -> list[str]:
        return sorted(link.permission_code for link in self.permission_links)


class RolePermission(TenantMixin, Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("roles.id"), primary_key=True)
    permission_code: Mapped[str] = mapped_column(Text, ForeignKey("permissions.code"), primary_key=True)

    role: Mapped[Role] = relationship(back_populates="permission_links")


class Membership(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "user_company_memberships"
    __entity_type__ = "membership"
    __audit_parent__ = ("user", "user")

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    user: Mapped[User] = relationship(back_populates="memberships", foreign_keys=[user_id])
    company: Mapped[Company] = relationship(
        primaryjoin="Membership.company_id == Company.id", foreign_keys="Membership.company_id", viewonly=True
    )
    role_links: Mapped[list["MembershipRole"]] = relationship(
        back_populates="membership", cascade="all, delete-orphan", lazy="select"
    )


class MembershipRole(TenantMixin, Base):
    __tablename__ = "membership_roles"
    membership_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("user_company_memberships.id"), primary_key=True
    )
    role_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("roles.id"), primary_key=True)

    membership: Mapped[Membership] = relationship(back_populates="role_links")
    role: Mapped[Role] = relationship()


class UserSession(IdMixin, Base):
    """Sesion de servidor (ADR-006). Solo se guarda el SHA-256 del token."""

    __tablename__ = "sessions"
    token_hash: Mapped[bytes] = mapped_column(LargeBinary)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    active_company_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)


class PasswordResetToken(IdMixin, Base):
    __tablename__ = "password_reset_tokens"
    token_hash: Mapped[bytes] = mapped_column(LargeBinary)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FiscalYear(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "fiscal_years"
    __entity_type__ = "fiscal_year"
    code: Mapped[str] = mapped_column(Text)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, default="open")


class DocumentSeries(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "document_series"
    __entity_type__ = "document_series"
    document_type: Mapped[str] = mapped_column(Text)
    code: Mapped[str] = mapped_column(Text)
    prefix: Mapped[str] = mapped_column(Text)
    padding: Mapped[int] = mapped_column(SmallInteger, default=4)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DocumentSequence(TenantMixin, Base):
    __tablename__ = "document_sequences"
    series_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("document_series.id"), primary_key=True)
    fiscal_year_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("fiscal_years.id"), primary_key=True
    )
    next_number: Mapped[int] = mapped_column(default=1)
    last_document_date: Mapped[date | None] = mapped_column(Date)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    """Auditoria append-only (tabla particionada por mes; PK (id, occurred_at))."""

    __tablename__ = "audit_log"
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid7)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    company_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    entity_type: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    parent_entity_type: Mapped[str | None] = mapped_column(Text)
    parent_entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    action: Mapped[str] = mapped_column(Text)
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    request_id: Mapped[str | None] = mapped_column(Text)
    ip: Mapped[str | None] = mapped_column(INET)


class DomainEvent(Base):
    """Evento de dominio contable (append-only; solo cambian las columnas de procesamiento)."""

    __tablename__ = "domain_events"
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid7)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id"))
    event_type: Mapped[str] = mapped_column(Text)
    aggregate_type: Mapped[str] = mapped_column(Text)
    aggregate_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    accounting_status: Mapped[str] = mapped_column(Text, default="pending")
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_message: Mapped[str | None] = mapped_column(Text)
