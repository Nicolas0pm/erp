"""Terceros unificados: clientes y proveedores (ADR-020, RF-MAE-001/002/003/013)."""

import re
import uuid
from typing import Any, Literal

from sqlalchemy import Integer, Select, cast, func, select, text
from sqlalchemy.orm import Session, selectinload

from erp.modules.core.models import CompanySettings
from erp.modules.masterdata.models import Partner, PartnerAddress, PartnerBankAccount, PartnerContact
from erp.modules.masterdata.schemas import (
    BankAccountOut,
    PartnerAddressOut,
    PartnerContactOut,
    PartnerIn,
    PartnerListItem,
    PartnerOut,
    PartnerPatch,
    PartnerWarning,
    TaxIdCheckOut,
    TaxIdMatch,
)
from erp.shared.dbutil import bump, check_version, flush_checked, user_refs
from erp.shared.errors import conflict, not_found, unprocessable
from erp.shared.ids import uuid7
from erp.shared.pagination import ListParams, apply_sort, ilike_any, paginate
from erp.shared.security import Principal

Role = Literal["customer", "supplier"]
PREFIX = {"customer": "C", "supplier": "P"}
SORTABLE = {
    "code": Partner.code,
    "name": Partner.name,
    "tax_id": Partner.tax_id,
    "email": Partner.email,
    "created_at": Partner.created_at,
}
_REFS = unprocessable(
    "payment_term_id", "INVALID_REFERENCE", "La condicion o el metodo de pago, la moneda o el comercial no existe"
)


def _flag(role: Role) -> Any:
    return Partner.is_customer if role == "customer" else Partner.is_supplier


def norm_tax_id(tax_id: str | None) -> str | None:
    if not tax_id:
        return None
    n = re.sub(r"[^A-Za-z0-9]", "", tax_id).upper()
    return n or None


# ------------------------------------------------------------------ salida
def _out(db: Session, p: Partner, warnings: list[PartnerWarning] | None = None) -> PartnerOut:
    refs = user_refs(db, [p.created_by, p.updated_by])
    return PartnerOut(
        id=p.id, code=p.code, name=p.name, trade_name=p.trade_name, tax_id=p.tax_id, email=p.email, phone=p.phone,
        website=p.website, currency_code=p.currency_code,
        customer_payment_term_id=p.customer_payment_term_id, customer_payment_method_id=p.customer_payment_method_id,
        credit_limit=p.credit_limit, salesperson_id=p.salesperson_id,
        supplier_payment_term_id=p.supplier_payment_term_id, supplier_payment_method_id=p.supplier_payment_method_id,
        addresses=[PartnerAddressOut.model_validate(a) for a in p.addresses],
        contacts=[PartnerContactOut.model_validate(c) for c in p.contacts],
        bank_accounts=[BankAccountOut.model_validate(b) for b in p.bank_accounts],
        notes=p.notes, is_customer=p.is_customer, is_supplier=p.is_supplier, is_active=p.is_active, version=p.version,
        created_at=p.created_at, created_by=refs.get(p.created_by) if p.created_by else None,
        updated_at=p.updated_at, updated_by=refs.get(p.updated_by) if p.updated_by else None,
        warnings=warnings or None,
    )  # fmt: skip


def _load(db: Session, partner_id: uuid.UUID, role: Role | None) -> Partner:
    q = (
        select(Partner)
        .where(Partner.id == partner_id)
        .options(selectinload(Partner.addresses), selectinload(Partner.contacts), selectinload(Partner.bank_accounts))
        .execution_options(populate_existing=True)
    )
    if role:
        q = q.where(_flag(role).is_(True))
    p = db.execute(q).scalar_one_or_none()
    if p is None:
        raise not_found("Tercero")
    return p


def get_partner(p: Principal, partner_id: uuid.UUID, role: Role) -> PartnerOut:
    return _out(p.db, _load(p.db, partner_id, role))


# ------------------------------------------------------------------ listado
def list_stmt(role: Role, params: ListParams, is_active: bool | None, salesperson_id: uuid.UUID | None) -> Select[Any]:
    city = PartnerAddress.city
    stmt = (
        select(Partner, city.label("city"))
        .outerjoin(
            PartnerAddress,
            (PartnerAddress.partner_id == Partner.id)
            & (PartnerAddress.type == "billing")
            & PartnerAddress.is_default.is_(True),
        )
        .where(_flag(role).is_(True))
    )
    if is_active is not None:
        stmt = stmt.where(Partner.is_active.is_(is_active))
    if salesperson_id:
        stmt = stmt.where(Partner.salesperson_id == salesperson_id)
    if params.q:
        stmt = stmt.where(
            ilike_any(params.q, Partner.name, Partner.trade_name, Partner.code, Partner.tax_id, Partner.email)
        )
    return apply_sort(stmt, params, {**SORTABLE, "city": city}, ["name"], Partner.id)


def list_partners(
    p: Principal, role: Role, params: ListParams, is_active: bool | None, salesperson_id: uuid.UUID | None
) -> tuple[list[PartnerListItem], int]:
    rows, total = paginate(p.db, list_stmt(role, params, is_active, salesperson_id), params, scalars=False)
    items = [
        PartnerListItem(
            id=x.id,
            code=x.code,
            name=x.name,
            tax_id=x.tax_id,
            city=c,
            email=x.email,
            phone=x.phone,
            is_active=x.is_active,
        )
        for x, c in rows
    ]
    return items, total


# ------------------------------------------------------------------ NIF
def _tax_matches(db: Session, tax_id: str | None, exclude_id: uuid.UUID | None) -> list[TaxIdMatch]:
    norm = norm_tax_id(tax_id)
    if norm is None:
        return []
    q = select(Partner).where(Partner.tax_id_norm == norm).order_by(Partner.code).limit(20)
    if exclude_id:
        q = q.where(Partner.id != exclude_id)
    return [
        TaxIdMatch(id=m.id, code=m.code, name=m.name, is_customer=m.is_customer, is_supplier=m.is_supplier)
        for m in db.execute(q).scalars()
    ]


def tax_id_check(p: Principal, tax_id: str, exclude_id: uuid.UUID | None) -> TaxIdCheckOut:
    return TaxIdCheckOut(matches=_tax_matches(p.db, tax_id, exclude_id))


def _uniqueness_mode(db: Session, company_id: uuid.UUID) -> str:
    s = db.get(CompanySettings, company_id)
    return s.tax_id_uniqueness if s else "warn"


def _tax_warnings(p: Principal, tax_id: str | None, exclude_id: uuid.UUID | None) -> list[PartnerWarning]:
    """'block': 409 DUPLICATE_TAX_ID; 'warn': devuelve el aviso en la respuesta."""
    matches = _tax_matches(p.db, tax_id, exclude_id)
    if not matches:
        return []
    if _uniqueness_mode(p.db, p.active_company) == "block":
        raise conflict(
            "DUPLICATE_TAX_ID", "Ya existe un tercero con ese NIF", matches=[m.model_dump(mode="json") for m in matches]
        )
    return [PartnerWarning(code="DUPLICATE_TAX_ID", matches=matches)]


# ------------------------------------------------------------------ codigos
def _next_code(db: Session, company_id: uuid.UUID, role: Role) -> str:
    prefix = PREFIX[role]
    db.execute(text("select pg_advisory_xact_lock(hashtext(:k))"), {"k": f"partner_code:{company_id}:{prefix}"})
    n = db.execute(
        select(func.max(cast(func.substring(Partner.code, len(prefix) + 2), Integer))).where(
            Partner.code.op("~")(f"^{prefix}-[0-9]+$")
        )
    ).scalar_one()
    return f"{prefix}-{(n or 0) + 1:05d}"


# ------------------------------------------------------------------ colecciones
def _sync(
    db: Session, owner: Partner, attr: str, model: type[Any], items: list[Any], fields: list[str], label: str
) -> None:
    """Reemplazo completo de una coleccion hija (id = actualizar, sin id = crear, ausente = borrar)."""
    current: dict[uuid.UUID, Any] = {c.id: c for c in getattr(owner, attr)}
    incoming_ids = {i.id for i in items if i.id is not None}
    unknown = incoming_ids - set(current)
    if unknown:
        raise unprocessable(attr, "INVALID_ID", f"{label}: id desconocido")
    # Fase A: quitar defaults/primarios que dejan de serlo y borrar los ausentes (indices unicos parciales)
    flag = "is_primary" if hasattr(model, "is_primary") else "is_default"
    final = {i.id: i for i in items if i.id}
    for cid, c in list(current.items()):
        if cid not in final:
            getattr(owner, attr).remove(c)
        elif getattr(c, flag) and not getattr(final[cid], flag):
            setattr(c, flag, False)
    db.flush()
    # Fase B: aplicar
    for it in items:
        data = {f: getattr(it, f) for f in fields}
        if it.id is None:
            getattr(owner, attr).append(model(id=uuid7(), company_id=owner.company_id, **data))
        else:
            row = current[it.id]
            for k, v in data.items():
                setattr(row, k, v)


_ADDR = ["type", "label", "street", "street2", "city", "postal_code", "province", "country_code", "is_default"]
_CONT = ["name", "role", "email", "phone", "is_primary"]
_BANK = ["iban", "bic", "holder", "is_default"]

_SCALARS = [
    "name", "trade_name", "tax_id", "email", "phone", "website", "currency_code", "customer_payment_term_id",
    "customer_payment_method_id", "credit_limit", "salesperson_id", "supplier_payment_term_id",
    "supplier_payment_method_id", "notes",
]  # fmt: skip


# ------------------------------------------------------------------ operaciones
def create_partner(p: Principal, data: PartnerIn, role: Role) -> PartnerOut:
    db = p.db
    code = data.code or _next_code(db, p.active_company, role)
    warnings = _tax_warnings(p, data.tax_id, None)
    partner = Partner(
        id=uuid7(), company_id=p.active_company, code=code, is_customer=role == "customer",
        is_supplier=role == "supplier", is_active=True,
        **{k: getattr(data, k) for k in _SCALARS},
    )  # fmt: skip
    db.add(partner)
    flush_checked(db, _overrides(code), fk_error=_REFS)
    _sync(db, partner, "addresses", PartnerAddress, data.addresses, _ADDR, "Direccion")
    _sync(db, partner, "contacts", PartnerContact, data.contacts, _CONT, "Contacto")
    _sync(db, partner, "bank_accounts", PartnerBankAccount, data.bank_accounts, _BANK, "Cuenta")
    flush_checked(db, _overrides(code), fk_error=_REFS)
    return _out(db, _load(db, partner.id, None), warnings)


def _overrides(code: str | None) -> dict[str, Any]:
    return {
        "partners_company_id_code_key": conflict(
            "DUPLICATE", f"Ya existe un tercero con el codigo {code}" if code else None
        ),
        "ux_partners_tax_id_block": conflict("DUPLICATE_TAX_ID", "Ya existe un tercero con ese NIF"),
        "partner_bank_accounts_partner_id_iban_key": conflict("DUPLICATE", "Cuenta bancaria repetida"),
    }


def update_partner(p: Principal, partner_id: uuid.UUID, data: PartnerPatch, role: Role) -> PartnerOut:
    db = p.db
    partner = _load(db, partner_id, role)
    check_version(partner, data.version)
    sent = data.model_fields_set - {"version", "addresses", "contacts", "bank_accounts", "code"}
    warnings: list[PartnerWarning] = []
    if "tax_id" in sent and data.tax_id != partner.tax_id:
        warnings = _tax_warnings(p, data.tax_id, partner.id)
    for k in sent:
        v = getattr(data, k)
        if v is None and k == "name":
            continue
        setattr(partner, k, v)
    if "code" in data.model_fields_set and data.code and data.code != partner.code:
        partner.code = data.code
    if data.addresses is not None or data.contacts is not None or data.bank_accounts is not None:
        bump(partner)  # cambios solo en hijas tambien suben la version (y se hace antes: un UPDATE por peticion)
    flush_checked(db, _overrides(data.code), fk_error=_REFS)
    if data.addresses is not None:
        _sync(db, partner, "addresses", PartnerAddress, data.addresses, _ADDR, "Direccion")
    if data.contacts is not None:
        _sync(db, partner, "contacts", PartnerContact, data.contacts, _CONT, "Contacto")
    if data.bank_accounts is not None:
        _sync(db, partner, "bank_accounts", PartnerBankAccount, data.bank_accounts, _BANK, "Cuenta")
    flush_checked(db, _overrides(data.code), fk_error=_REFS)
    return _out(db, _load(db, partner.id, None), warnings)


def set_active(p: Principal, partner_id: uuid.UUID, version: int, active: bool, role: Role) -> PartnerOut:
    partner = _load(p.db, partner_id, role)
    check_version(partner, version)
    partner.is_active = active
    flush_checked(p.db)
    return _out(p.db, _load(p.db, partner.id, None))


def delete_partner(p: Principal, partner_id: uuid.UUID, role: Role) -> None:
    partner = _load(p.db, partner_id, role)
    other_flag = partner.is_supplier if role == "customer" else partner.is_customer
    if other_flag:
        raise conflict("HAS_DEPENDENCIES", "El tercero tambien actua como cliente/proveedor: desactivalo en su lugar")
    p.db.delete(partner)
    flush_checked(
        p.db, fk_error=conflict("HAS_DEPENDENCIES", "El tercero tiene documentos asociados: solo se puede desactivar")
    )


def enable_role(p: Principal, partner_id: uuid.UUID, from_role: Role, new_role: Role) -> PartnerOut:
    partner = _load(p.db, partner_id, from_role)
    if new_role == "supplier":
        partner.is_supplier = True
    else:
        partner.is_customer = True
    flush_checked(p.db)
    return _out(p.db, _load(p.db, partner.id, None))


def export_stmt(
    role: Role, params: ListParams, is_active: bool | None, salesperson_id: uuid.UUID | None
) -> Select[Any]:
    return list_stmt(role, params, is_active, salesperson_id)
