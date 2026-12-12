"""Esquemas Pydantic del nucleo (fuente del OpenAPI). Contrato: docs/03-api.md §1."""

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator

from erp.shared.schemas import (
    AddressIn,
    AddressOut,
    ApiModel,
    CurrencyCode,
    LongText,
    Name,
    ShortText,
    StrictIn,
    UserRef,
    VersionIn,
)

Password = Annotated[str, Field(min_length=1, max_length=256)]


def _email(v: str) -> str:
    v = v.strip().lower()
    if "@" not in v or v.index("@") < 1 or len(v) > 254 or " " in v or "." not in v.split("@")[-1]:
        raise ValueError("INVALID_EMAIL")
    return v


Email = Annotated[str, Field(max_length=254, examples=["ana@empresa.es"])]


# ---------------------------------------------------------------- auth
class LoginIn(StrictIn):
    email: Email
    password: Password

    @field_validator("email")
    @classmethod
    def _norm(cls, v: str) -> str:
        return v.strip().lower()


class UserBrief(ApiModel):
    id: uuid.UUID
    email: str
    name: str
    locale: str | None


class ActiveCompanyOut(ApiModel):
    id: uuid.UUID
    name: str
    base_currency: str
    locale: str
    timezone: str
    date_format: str
    logo_url: str | None


class CompanyRef(ApiModel):
    id: uuid.UUID
    name: str


class SessionInfo(ApiModel):
    idle_timeout_minutes: int
    idle_expires_at: datetime
    expires_at: datetime


class MeOut(ApiModel):
    user: UserBrief
    active_company: ActiveCompanyOut | None
    companies: list[CompanyRef]
    permissions: list[str]
    session: SessionInfo
    is_demo: bool  # sesion de demostracion (solo lectura)


class SwitchCompanyIn(StrictIn):
    company_id: uuid.UUID


class PasswordChangeIn(StrictIn):
    current_password: Password
    new_password: Password


class PasswordForgotIn(StrictIn):
    email: Email


class PasswordResetIn(StrictIn):
    token: Annotated[str, Field(min_length=10, max_length=200)]
    new_password: Password


# ---------------------------------------------------------------- usuarios
class AssignmentIn(StrictIn):
    company_id: uuid.UUID
    role_ids: list[uuid.UUID] = []
    is_default: bool = False


class RoleBrief(ApiModel):
    id: uuid.UUID
    name: str


class AssignmentOut(ApiModel):
    company_id: uuid.UUID
    company_name: str
    roles: list[RoleBrief]
    is_default: bool


class UserCreate(StrictIn):
    email: Email
    name: Name
    password: Password | None = None
    assignments: list[AssignmentIn] = Field(min_length=1)

    @field_validator("email")
    @classmethod
    def _norm(cls, v: str) -> str:
        return _email(v)


class UserUpdate(VersionIn):
    name: Name | None = None
    email: Email | None = None
    locale: Annotated[str, Field(pattern=r"^[a-z]{2}(-[A-Z]{2})?$")] | None = None

    @field_validator("email")
    @classmethod
    def _norm(cls, v: str | None) -> str | None:
        return None if v is None else _email(v)


class UserOut(ApiModel):
    id: uuid.UUID
    email: str
    name: str
    is_active: bool
    locked_until: datetime | None
    last_login_at: datetime | None
    assignments: list[AssignmentOut]
    version: int


class CompanyRolesIn(StrictIn):
    assignments: list[AssignmentIn]


class PasswordResetRequestIn(StrictIn):
    send_email: bool = False


class PasswordResetLinkOut(ApiModel):
    reset_url: str | None


# ---------------------------------------------------------------- roles y permisos
class PermissionOut(ApiModel):
    module: str
    resource: str
    action: str
    code: str
    label_key: str


class RoleCreate(StrictIn):
    name: Name
    description: LongText | None = None
    permission_codes: list[str] = []
    copy_from_role_id: uuid.UUID | None = None


class RoleUpdate(VersionIn):
    name: Name | None = None
    description: LongText | None = None
    permission_codes: list[str] | None = None


class RoleOut(ApiModel):
    id: uuid.UUID
    name: str
    description: str | None
    is_system: bool
    permission_codes: list[str]
    user_count: int
    version: int


# ---------------------------------------------------------------- empresa
class CompanyOut(ApiModel):
    id: uuid.UUID
    legal_name: str
    trade_name: str | None
    tax_id: str
    address: AddressOut
    base_currency: str
    fiscal_year_start_month: int
    logo_url: str | None
    version: int


class CompanyUpdate(VersionIn):
    legal_name: Name | None = None
    trade_name: ShortText | None = None
    tax_id: Annotated[str, Field(min_length=1, max_length=40)] | None = None
    address: AddressIn | None = None
    base_currency: CurrencyCode | None = None
    fiscal_year_start_month: Annotated[int, Field(ge=1, le=12)] | None = None


class CompanyCreate(StrictIn):
    legal_name: Name
    trade_name: ShortText | None = None
    tax_id: Annotated[str, Field(min_length=1, max_length=40)]
    address: AddressIn | None = None
    base_currency: CurrencyCode = "EUR"
    fiscal_year_start_month: Annotated[int, Field(ge=1, le=12)] = 1
    timezone: str = "Europe/Madrid"
    locale: str = "es-ES"


class SettingsOut(ApiModel):
    locale: str
    timezone: str
    date_format: str
    session_idle_minutes: int
    default_prices_include_tax: bool
    tax_id_uniqueness: Literal["warn", "block"]
    tax_rounding: Literal["document", "line"]
    default_warehouse_id: uuid.UUID | None
    default_payment_term_id: uuid.UUID | None
    version: int


class SettingsUpdate(VersionIn):
    locale: Annotated[str, Field(pattern=r"^[a-z]{2}(-[A-Z]{2})?$")] | None = None
    timezone: Annotated[str, Field(max_length=64)] | None = None
    date_format: Annotated[str, Field(max_length=20)] | None = None
    session_idle_minutes: Annotated[int, Field(ge=5, le=480)] | None = None
    default_prices_include_tax: bool | None = None
    tax_id_uniqueness: Literal["warn", "block"] | None = None
    tax_rounding: Literal["document", "line"] | None = None
    default_warehouse_id: uuid.UUID | None = None
    default_payment_term_id: uuid.UUID | None = None


class LogoOut(ApiModel):
    logo_url: str


class FiscalYearIn(StrictIn):
    code: Annotated[str, Field(min_length=1, max_length=20)]
    start_date: date
    end_date: date


class FiscalYearOut(ApiModel):
    id: uuid.UUID
    code: str
    start_date: date
    end_date: date
    status: Literal["open", "closed"]


# ---------------------------------------------------------------- series
DocumentType = Literal[
    "sales_quote", "sales_order", "sales_delivery", "sales_invoice", "sales_credit_note",
    "purchase_order", "purchase_receipt", "supplier_invoice", "inventory_adjustment",
    "payment_in", "payment_out",
]  # fmt: skip


class SeriesIn(StrictIn):
    document_type: DocumentType
    code: Annotated[str, Field(min_length=1, max_length=20)]
    prefix: Annotated[str, Field(pattern=r"^[A-Z0-9]{1,10}$")]
    padding: Annotated[int, Field(ge=3, le=8)] = 4
    is_default: bool = False


class SeriesUpdate(VersionIn):
    prefix: Annotated[str, Field(pattern=r"^[A-Z0-9]{1,10}$")] | None = None
    padding: Annotated[int, Field(ge=3, le=8)] | None = None
    is_default: bool | None = None
    is_active: bool | None = None


class NextNumberOut(ApiModel):
    fiscal_year_code: str
    next_number: int


class SeriesOut(ApiModel):
    id: uuid.UUID
    document_type: str
    code: str
    prefix: str
    padding: int
    is_default: bool
    is_active: bool
    next_numbers: list[NextNumberOut]
    version: int


# ---------------------------------------------------------------- auditoria
class AuditOut(ApiModel):
    id: uuid.UUID
    occurred_at: datetime
    user: UserRef | None
    entity_type: str
    entity_id: uuid.UUID | None
    parent_entity_type: str | None
    parent_entity_id: uuid.UUID | None
    action: str
    changes: dict[str, Any] | None
    request_id: str | None
    ip: str | None


class SystemStatusOut(ApiModel):
    db_size_bytes: int | None
    db_limit_bytes: int
    last_backup_at: datetime | None
    last_integrity_check: dict[str, Any] | None
