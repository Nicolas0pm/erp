"""Unidades, impuestos, monedas, condiciones y metodos de pago (RF-MAE-006/007/008/012)."""

import calendar
import uuid
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import Select, select, text
from sqlalchemy.orm import Session, selectinload

from erp.modules.core.models import Company, Currency
from erp.modules.masterdata.models import (
    CompanyCurrency,
    ExchangeRate,
    PaymentMethod,
    PaymentTerm,
    PaymentTermLine,
    Product,
    ProductTax,
    Tax,
    Uom,
    UomCategory,
)
from erp.modules.masterdata.schemas import (
    CurrencyOut,
    InstallmentOut,
    PaymentMethodCreate,
    PaymentMethodOut,
    PaymentMethodPatch,
    PaymentTermCreate,
    PaymentTermLineOut,
    PaymentTermOut,
    PaymentTermPatch,
    RateIn,
    RateOnOut,
    RateOut,
    TaxIn,
    TaxOut,
    TaxPatch,
    UomCategoryCreate,
    UomCategoryOut,
    UomCreate,
    UomOut,
    UomUpdate,
)
from erp.shared.dbutil import bump, check_version, flush_checked
from erp.shared.errors import AppError, conflict, not_found, unprocessable
from erp.shared.ids import uuid7
from erp.shared.pagination import ListParams, apply_sort, paginate
from erp.shared.security import Principal

# ============================================================ unidades de medida


def _uom_out(u: Uom) -> UomOut:
    return UomOut(id=u.id, category_id=u.category_id, code=u.code, name=u.name, ratio=u.ratio, rounding=u.rounding,
                  is_reference=u.is_reference, is_active=True, version=u.version)  # fmt: skip


def list_uom_categories(db: Session) -> list[UomCategoryOut]:
    cats = db.execute(select(UomCategory).options(selectinload(UomCategory.uoms)).order_by(UomCategory.name)).scalars()
    return [UomCategoryOut(id=c.id, name=c.name, uoms=[_uom_out(u) for u in c.uoms]) for c in cats]


def create_uom_category(p: Principal, data: UomCategoryCreate) -> UomCategoryOut:
    db = p.db
    cat = UomCategory(id=uuid7(), company_id=p.active_company, name=data.name)
    db.add(cat)
    flush_checked(
        db, {"uom_categories_company_id_name_key": conflict("DUPLICATE", "Ya existe una categoria con ese nombre")}
    )
    r = data.reference_uom
    db.add(Uom(company_id=p.active_company, category_id=cat.id, code=r.code, name=r.name, ratio=Decimal(1),
               rounding=r.rounding, is_reference=True))  # fmt: skip
    flush_checked(db, {"uoms_company_id_code_key": conflict("DUPLICATE", "Ya existe una unidad con ese codigo")})
    db.refresh(cat, ["uoms"])
    return UomCategoryOut(id=cat.id, name=cat.name, uoms=[_uom_out(u) for u in cat.uoms])


def create_uom(p: Principal, data: UomCreate) -> UomOut:
    db = p.db
    if db.get(UomCategory, data.category_id) is None:
        raise unprocessable("category_id", "INVALID_REFERENCE", "La categoria no existe")
    u = Uom(company_id=p.active_company, category_id=data.category_id, code=data.code, name=data.name, ratio=data.ratio,
            rounding=data.rounding, is_reference=False)  # fmt: skip
    db.add(u)
    flush_checked(db, {"uoms_company_id_code_key": conflict("DUPLICATE", "Ya existe una unidad con ese codigo")})
    return _uom_out(u)


def _uom_in_use(db: Session, uom_id: uuid.UUID) -> bool:
    return (
        db.execute(
            select(Product.id).where((Product.uom_id == uom_id) | (Product.purchase_uom_id == uom_id)).limit(1)
        ).first()
        is not None
    )


def update_uom(p: Principal, uom_id: uuid.UUID, data: UomUpdate) -> UomOut:
    db = p.db
    u = db.get(Uom, uom_id)
    if u is None:
        raise not_found("Unidad")
    check_version(u, data.version)
    if data.ratio is not None and data.ratio != u.ratio:
        if u.is_reference:
            raise unprocessable("ratio", "REFERENCE_RATIO_FIXED", "La unidad de referencia siempre vale 1")
        if _uom_in_use(db, u.id):
            raise conflict("UOM_IN_USE", "No se cambia el ratio de una unidad ya utilizada")
        u.ratio = data.ratio
    if data.name is not None:
        u.name = data.name
    if data.rounding is not None:
        u.rounding = data.rounding
    flush_checked(db)
    return _uom_out(u)


def delete_uom(p: Principal, uom_id: uuid.UUID) -> None:
    db = p.db
    u = db.get(Uom, uom_id)
    if u is None:
        raise not_found("Unidad")
    if (
        u.is_reference
        and db.execute(select(Uom.id).where(Uom.category_id == u.category_id, Uom.id != u.id).limit(1)).first()
    ):
        raise conflict("HAS_DEPENDENCIES", "No se borra la unidad de referencia de una categoria con mas unidades")
    db.delete(u)
    flush_checked(db, fk_error=conflict("HAS_DEPENDENCIES", "La unidad esta en uso"))


# ============================================================ impuestos
_LINE_TAX_TABLES = [
    "sales_quote_line_taxes", "sales_order_line_taxes", "sales_invoice_line_taxes",
    "purchase_order_line_taxes", "supplier_invoice_line_taxes",
]  # fmt: skip


def tax_in_use(db: Session, tax_id: uuid.UUID) -> bool:
    if db.execute(select(ProductTax.tax_id).where(ProductTax.tax_id == tax_id).limit(1)).first():
        return True
    for t in _LINE_TAX_TABLES:  # tablas de sprints posteriores: solo si existen (lista fija)
        if db.execute(text("select to_regclass(:t)"), {"t": t}).scalar_one() is not None:
            if db.execute(text(f"select 1 from {t} where tax_id = :i limit 1"), {"i": tax_id}).first():  # noqa: S608
                return True
    return False


def list_taxes(db: Session, scope: str | None, is_active: bool | None, valid_on: date | None) -> list[TaxOut]:
    q = select(Tax).order_by(Tax.scope, Tax.name, Tax.valid_from)
    if scope:
        q = q.where(Tax.scope == scope)
    if is_active is not None:
        q = q.where(Tax.is_active.is_(is_active))
    if valid_on:
        q = q.where(Tax.valid_from <= valid_on, (Tax.valid_to.is_(None)) | (Tax.valid_to >= valid_on))
    return [TaxOut.model_validate(t) for t in db.execute(q).scalars()]


_TAX_DUP = {
    "taxes_company_id_scope_name_valid_from_key": conflict(
        "DUPLICATE", "Ya existe un impuesto con ese nombre y vigencia"
    )
}


def create_tax(p: Principal, data: TaxIn) -> TaxOut:
    t = Tax(company_id=p.active_company, name=data.name, rate=data.rate, scope=data.scope,
            ledger_account_code=data.ledger_account_code, valid_from=data.valid_from or date(2000, 1, 1),
            valid_to=data.valid_to, is_active=True)  # fmt: skip
    p.db.add(t)
    flush_checked(p.db, _TAX_DUP)
    return TaxOut.model_validate(t)


def _tax(db: Session, tax_id: uuid.UUID) -> Tax:
    t = db.get(Tax, tax_id)
    if t is None:
        raise not_found("Impuesto")
    return t


def update_tax(p: Principal, tax_id: uuid.UUID, data: TaxPatch) -> TaxOut:
    t = _tax(p.db, tax_id)
    check_version(t, data.version)
    if data.rate is not None and data.rate != t.rate and tax_in_use(p.db, t.id):
        raise conflict(
            "TAX_IN_USE", "La tasa no se cambia si el impuesto se ha usado: crea uno nuevo con otra vigencia"
        )
    for k in data.model_fields_set - {"version"}:
        v = getattr(data, k)
        if v is None and k in {"name", "rate", "valid_from"}:
            continue
        setattr(t, k, v)
    if t.valid_to is not None and t.valid_to < t.valid_from:
        raise unprocessable("valid_to", "VALID_TO_BEFORE_FROM")
    flush_checked(p.db, _TAX_DUP)
    return TaxOut.model_validate(t)


def set_tax_active(p: Principal, tax_id: uuid.UUID, version: int, active: bool) -> TaxOut:
    t = _tax(p.db, tax_id)
    check_version(t, version)
    t.is_active = active
    flush_checked(p.db)
    return TaxOut.model_validate(t)


# ============================================================ monedas
def _base_currency(db: Session, company_id: uuid.UUID) -> str:
    return db.execute(select(Company.base_currency_code).where(Company.id == company_id)).scalar_one()


def list_currencies(p: Principal, enabled_only: bool) -> list[CurrencyOut]:
    db = p.db
    base = _base_currency(db, p.active_company)
    enabled = {
        c.currency_code
        for c in db.execute(select(CompanyCurrency).where(CompanyCurrency.is_enabled.is_(True))).scalars()
    }
    out = [
        CurrencyOut(
            code=c.code,
            name=c.name,
            symbol=c.symbol,
            decimals=c.decimals,
            enabled=c.code in enabled,
            is_base=c.code == base,
        )
        for c in db.execute(select(Currency).order_by(Currency.code)).scalars()
    ]
    return [c for c in out if c.enabled] if enabled_only else out


def _currency(db: Session, code: str) -> Currency:
    c = db.get(Currency, code)
    if c is None:
        raise not_found("Moneda")
    return c


def set_currency_enabled(p: Principal, code: str, enabled: bool) -> None:
    db = p.db
    _currency(db, code)
    if code == _base_currency(db, p.active_company) and not enabled:
        raise conflict("BASE_CURRENCY", "La moneda base no se puede deshabilitar")
    row = db.get(CompanyCurrency, {"currency_code": code, "company_id": p.active_company})
    if row is None:
        db.add(CompanyCurrency(company_id=p.active_company, currency_code=code, is_enabled=enabled))
    else:
        row.is_enabled = enabled
    flush_checked(db)


def _require_enabled(db: Session, p: Principal, code: str) -> None:
    _currency(db, code)
    row = db.get(CompanyCurrency, {"currency_code": code, "company_id": p.active_company})
    if code != _base_currency(db, p.active_company) and (row is None or not row.is_enabled):
        raise unprocessable("code", "CURRENCY_NOT_ENABLED", "La moneda no esta habilitada para la empresa")


def list_rates(
    p: Principal, code: str, params: ListParams, date_from: date | None, date_to: date | None
) -> tuple[list[RateOut], int]:
    _currency(p.db, code)
    stmt: Select[Any] = select(ExchangeRate).where(ExchangeRate.currency_code == code)
    if date_from:
        stmt = stmt.where(ExchangeRate.rate_date >= date_from)
    if date_to:
        stmt = stmt.where(ExchangeRate.rate_date <= date_to)
    stmt = apply_sort(
        stmt, params, {"date": ExchangeRate.rate_date, "rate": ExchangeRate.rate}, ["-date"], ExchangeRate.id
    )
    rows, total = paginate(p.db, stmt, params)
    return [RateOut(id=r.id, date=r.rate_date, rate=r.rate) for r in rows], total


def create_rate(p: Principal, code: str, data: RateIn) -> RateOut:
    _require_enabled(p.db, p, code)
    if code == _base_currency(p.db, p.active_company):
        raise unprocessable("code", "BASE_CURRENCY", "La moneda base siempre vale 1")
    r = ExchangeRate(company_id=p.active_company, currency_code=code, rate_date=data.date, rate=data.rate)
    p.db.add(r)
    flush_checked(
        p.db,
        {
            "exchange_rates_company_id_currency_code_rate_date_key": conflict(
                "DUPLICATE", "Ya hay un tipo para esa fecha"
            )
        },
    )
    return RateOut(id=r.id, date=r.rate_date, rate=r.rate)


def rate_on(p: Principal, code: str, on: date) -> RateOnOut:
    _currency(p.db, code)
    if code == _base_currency(p.db, p.active_company):
        return RateOnOut(date=on, rate=Decimal(1))
    r = p.db.execute(
        select(ExchangeRate)
        .where(ExchangeRate.currency_code == code, ExchangeRate.rate_date <= on)
        .order_by(ExchangeRate.rate_date.desc())
        .limit(1)
    ).scalar_one_or_none()
    if r is None:
        raise AppError(404, "NO_RATE", "No hay tipo de cambio vigente en esa fecha")
    return RateOnOut(date=r.rate_date, rate=r.rate)


# ============================================================ condiciones de pago
def _term_out(t: PaymentTerm) -> PaymentTermOut:
    return PaymentTermOut(
        id=t.id, name=t.name, is_active=t.is_active, version=t.version,
        lines=[PaymentTermLineOut(id=ln.id, percent=ln.percentage, days=ln.days, end_of_month=ln.end_of_month) for ln in t.lines],
    )  # fmt: skip


def _load_term(db: Session, term_id: uuid.UUID) -> PaymentTerm:
    t = db.execute(
        select(PaymentTerm)
        .where(PaymentTerm.id == term_id)
        .options(selectinload(PaymentTerm.lines))
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if t is None:
        raise not_found("Condicion de pago")
    return t


def _check_percent(lines: list[Any]) -> None:
    if sum((ln.percent for ln in lines), Decimal(0)) != Decimal(100):
        raise unprocessable("lines", "PERCENT_SUM_NOT_100", "Los porcentajes deben sumar 100")


def list_terms(db: Session) -> list[PaymentTermOut]:
    rows = db.execute(select(PaymentTerm).options(selectinload(PaymentTerm.lines)).order_by(PaymentTerm.name)).scalars()
    return [_term_out(t) for t in rows]


def get_term(db: Session, term_id: uuid.UUID) -> PaymentTermOut:
    return _term_out(_load_term(db, term_id))


def create_term(p: Principal, data: PaymentTermCreate) -> PaymentTermOut:
    _check_percent(data.lines)
    t = PaymentTerm(id=uuid7(), company_id=p.active_company, name=data.name, is_active=True)
    t.lines = [
        PaymentTermLine(
            id=uuid7(),
            company_id=p.active_company,
            seq=i,
            percentage=ln.percent,
            days=ln.days,
            end_of_month=ln.end_of_month,
        )
        for i, ln in enumerate(data.lines, 1)
    ]
    p.db.add(t)
    flush_checked(
        p.db, {"payment_terms_company_id_name_key": conflict("DUPLICATE", "Ya existe una condicion con ese nombre")}
    )
    return _term_out(_load_term(p.db, t.id))


def update_term(p: Principal, term_id: uuid.UUID, data: PaymentTermPatch) -> PaymentTermOut:
    db = p.db
    t = _load_term(db, term_id)
    check_version(t, data.version)
    if data.name is not None:
        t.name = data.name
    if data.is_active is not None:
        t.is_active = data.is_active
    if data.lines is not None:
        _check_percent(data.lines)
        bump(t)
        t.lines.clear()
        db.flush()  # borra las lineas anteriores antes de insertar (unique term+seq)
        t.lines = [
            PaymentTermLine(
                id=uuid7(),
                company_id=t.company_id,
                seq=i,
                percentage=ln.percent,
                days=ln.days,
                end_of_month=ln.end_of_month,
            )
            for i, ln in enumerate(data.lines, 1)
        ]
    flush_checked(
        db, {"payment_terms_company_id_name_key": conflict("DUPLICATE", "Ya existe una condicion con ese nombre")}
    )
    return _term_out(_load_term(db, t.id))


def delete_term(p: Principal, term_id: uuid.UUID) -> None:
    t = _load_term(p.db, term_id)
    p.db.delete(t)
    flush_checked(p.db, fk_error=conflict("HAS_DEPENDENCIES", "La condicion esta en uso por terceros o ajustes"))


def simulate_term(db: Session, term_id: uuid.UUID, on: date, amount: Decimal) -> list[InstallmentOut]:
    """Vencimientos de `amount`: el ultimo absorbe el redondeo para que la suma sea exacta."""
    t = _load_term(db, term_id)
    cent = Decimal("0.01")
    out: list[InstallmentOut] = []
    assigned = Decimal(0)
    for i, ln in enumerate(t.lines):
        if i == len(t.lines) - 1:
            part = amount - assigned
        else:
            part = (amount * ln.percentage / Decimal(100)).quantize(cent, rounding=ROUND_HALF_UP)
        assigned += part
        due = on + timedelta(days=ln.days)
        if ln.end_of_month:
            due = date(due.year, due.month, calendar.monthrange(due.year, due.month)[1])
        out.append(InstallmentOut(due_date=due, amount=part))
    return out


# ============================================================ metodos de pago
_METHOD_DUP = {"payment_methods_company_id_code_key": conflict("DUPLICATE", "Ya existe un metodo con ese codigo")}


def list_methods(db: Session) -> list[PaymentMethodOut]:
    return [
        PaymentMethodOut.model_validate(m)
        for m in db.execute(select(PaymentMethod).order_by(PaymentMethod.name)).scalars()
    ]


def _method(db: Session, mid: uuid.UUID) -> PaymentMethod:
    m = db.get(PaymentMethod, mid)
    if m is None:
        raise not_found("Metodo de pago")
    return m


def get_method(db: Session, mid: uuid.UUID) -> PaymentMethodOut:
    return PaymentMethodOut.model_validate(_method(db, mid))


def create_method(p: Principal, data: PaymentMethodCreate) -> PaymentMethodOut:
    m = PaymentMethod(company_id=p.active_company, code=data.code, name=data.name, kind=data.kind, is_active=True)
    p.db.add(m)
    flush_checked(p.db, _METHOD_DUP)
    return PaymentMethodOut.model_validate(m)


def update_method(p: Principal, mid: uuid.UUID, data: PaymentMethodPatch) -> PaymentMethodOut:
    m = _method(p.db, mid)
    check_version(m, data.version)
    for k in data.model_fields_set - {"version"}:
        v = getattr(data, k)
        if v is not None:
            setattr(m, k, v)
    flush_checked(p.db, _METHOD_DUP)
    return PaymentMethodOut.model_validate(m)


def delete_method(p: Principal, mid: uuid.UUID) -> None:
    m = _method(p.db, mid)
    p.db.delete(m)
    flush_checked(p.db, fk_error=conflict("HAS_DEPENDENCIES", "El metodo esta en uso"))
