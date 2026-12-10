"""Empresa, ajustes, ejercicios fiscales y series de numeracion (RF-NUC-004, 006, 007)."""

import uuid
from datetime import date

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from erp.modules.core.auth_service import LOGO_URL
from erp.modules.core.models import (
    Company,
    CompanySettings,
    Currency,
    DocumentSequence,
    DocumentSeries,
    FiscalYear,
    Membership,
    MembershipRole,
    Permission,
    Role,
    RolePermission,
)
from erp.modules.core.schemas import (
    CompanyCreate,
    CompanyOut,
    CompanyUpdate,
    FiscalYearIn,
    FiscalYearOut,
    NextNumberOut,
    SeriesIn,
    SeriesOut,
    SeriesUpdate,
    SettingsOut,
    SettingsUpdate,
)
from erp.shared.context import RequestContext, get_ctx, set_ctx
from erp.shared.dbutil import check_version, flush_checked
from erp.shared.errors import conflict, not_found, unprocessable
from erp.shared.permission_catalog import DEFAULT_ROLES, role_permission_codes
from erp.shared.security import Principal

LOGO_MAX_BYTES = 512 * 1024
LOGO_TYPES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}

SERIES_DEFAULTS = [
    ("sales_quote", "PRE"), ("sales_order", "PED"), ("sales_delivery", "ALB"), ("sales_invoice", "FV"),
    ("sales_credit_note", "FR"), ("purchase_order", "OC"), ("purchase_receipt", "REC"),
    ("supplier_invoice", "FP"), ("inventory_adjustment", "AJ"), ("payment_in", "CO"), ("payment_out", "PG"),
]  # fmt: skip
# Tablas de documentos que bloquean el cambio de moneda base (existen segun el sprint)
_DOC_TABLES = ["sales_invoices", "supplier_invoices", "sales_orders", "purchase_orders", "payments", "stock_moves"]


# ------------------------------------------------------------------ empresa
def company_out(c: Company) -> CompanyOut:
    from erp.shared.schemas import AddressOut

    return CompanyOut(
        id=c.id, legal_name=c.legal_name, trade_name=c.trade_name, tax_id=c.tax_id,
        address=AddressOut(street=c.street, street2=c.street2, city=c.city, postal_code=c.postal_code,
                           province=c.province, country_code=c.country_code),
        base_currency=c.base_currency_code, fiscal_year_start_month=c.fiscal_year_start_month,
        logo_url=LOGO_URL if c.logo_mime else None, version=c.version,
    )  # fmt: skip


def current_company(db: Session, company_id: uuid.UUID) -> Company:
    c = db.get(Company, company_id)
    if c is None:
        raise not_found("Empresa")
    return c


def _has_documents(db: Session) -> bool:
    for t in _DOC_TABLES:
        if db.execute(text("select to_regclass(:t)"), {"t": t}).scalar_one() is not None:
            # nombre de tabla de una lista fija (no es entrada del usuario)
            if db.execute(text(f"select 1 from {t} limit 1")).first():  # noqa: S608
                return True
    return False


def update_company(p: Principal, data: CompanyUpdate) -> CompanyOut:
    db = p.db
    c = current_company(db, p.active_company)
    check_version(c, data.version)
    fields = data.model_dump(exclude_unset=True, exclude={"version", "address", "base_currency"})
    for k, v in fields.items():
        setattr(c, k, v)
    if data.address is not None:
        a = data.address
        c.street, c.street2, c.city, c.postal_code, c.province, c.country_code = (
            a.street, a.street2, a.city, a.postal_code, a.province, a.country_code,
        )  # fmt: skip
    if data.base_currency is not None and data.base_currency != c.base_currency_code:
        if db.get(Currency, data.base_currency) is None:
            raise unprocessable("base_currency", "UNKNOWN_CURRENCY", "La moneda no existe")
        if _has_documents(db):
            raise unprocessable("base_currency", "CURRENCY_LOCKED", "La moneda base no se puede cambiar con documentos")
        _enable_currency(db, c.id, data.base_currency)
        c.base_currency_code = data.base_currency
    flush_checked(db, fk_error=unprocessable("base_currency", "UNKNOWN_CURRENCY"))
    return company_out(c)


def _enable_currency(db: Session, company_id: uuid.UUID, code: str) -> None:
    from sqlalchemy.dialects.postgresql import insert

    from erp.modules.masterdata.models import CompanyCurrency

    db.execute(
        insert(CompanyCurrency)
        .values(company_id=company_id, currency_code=code, is_enabled=True)
        .on_conflict_do_update(index_elements=["company_id", "currency_code"], set_={"is_enabled": True})
    )


def save_logo(p: Principal, content: bytes, content_type: str | None) -> str:
    if len(content) > LOGO_MAX_BYTES:
        from erp.shared.errors import AppError

        raise AppError(413, "PAYLOAD_TOO_LARGE", "El logo supera 512 KB")
    mime = _sniff(content)
    if mime is None:
        raise unprocessable("file", "UNSUPPORTED_FILE_TYPE", "Solo se admiten imagenes PNG o JPEG validas")
    c = current_company(p.db, p.active_company)
    c.logo = content
    c.logo_mime = mime
    flush_checked(p.db)
    return LOGO_URL


LOGO_MAX_PIXELS = 16_000_000
_END_MARKERS = {"image/png": b"IEND\xaeB`\x82", "image/jpeg": b"\xff\xd9"}
_PIL_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg"}


def _sniff(content: bytes) -> str | None:
    """Solo PNG o JPEG, y solo si el archivo COMPLETO se decodifica como imagen (no basta con los magic bytes).

    SVG se rechaza: es un documento activo (scripts, entidades externas) y no hace falta para un logo (S6).
    """
    if not any(content.startswith(magic) for magic in LOGO_TYPES.values()):
        return None
    import io
    import warnings

    from PIL import Image

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # DecompressionBombWarning y similares cuentan como invalido
            with Image.open(io.BytesIO(content)) as img:
                fmt = img.format or ""
                if img.width * img.height > LOGO_MAX_PIXELS:
                    return None
                img.verify()  # comprueba la estructura y los CRC de todos los bloques
            with Image.open(io.BytesIO(content)) as img:
                img.load()  # decodifica todos los pixeles
    except Exception:
        return None
    mime = _PIL_FORMATS.get(fmt)
    if not mime or not content.startswith(LOGO_TYPES[mime]):
        return None
    # Nada de datos tras el final de la imagen (carga oculta / poliglotas)
    tail = _END_MARKERS[mime]
    return mime if content.endswith(tail) else None


def get_logo(db: Session, company_id: uuid.UUID) -> tuple[bytes, str]:
    c = db.get(Company, company_id)
    if c is None or c.logo is None or c.logo_mime is None:
        raise not_found("Logo")
    return bytes(c.logo), c.logo_mime


# ------------------------------------------------------------------ ajustes
def _settings(db: Session, company_id: uuid.UUID) -> CompanySettings:
    s = db.get(CompanySettings, company_id)
    if s is None:
        raise not_found("Ajustes")
    return s


def settings_out(c: Company, s: CompanySettings) -> SettingsOut:
    return SettingsOut(
        locale=c.locale, timezone=c.timezone, date_format=c.date_format,
        session_idle_minutes=s.session_idle_minutes, default_prices_include_tax=s.default_prices_include_tax,
        tax_id_uniqueness=s.tax_id_uniqueness,
        tax_rounding=s.tax_rounding,
        default_warehouse_id=s.default_warehouse_id, default_payment_term_id=s.default_payment_term_id,
        version=s.version,
    )  # fmt: skip


def get_settings_out(db: Session, company_id: uuid.UUID) -> SettingsOut:
    return settings_out(current_company(db, company_id), _settings(db, company_id))


def update_settings(p: Principal, data: SettingsUpdate) -> SettingsOut:
    db = p.db
    c = current_company(db, p.active_company)
    s = _settings(db, p.active_company)
    check_version(s, data.version)
    f = data.model_dump(exclude_unset=True, exclude={"version"})
    for k in ("locale", "timezone", "date_format"):
        if f.get(k) is not None:
            setattr(c, k, f.pop(k))
        else:
            f.pop(k, None)
    for k, v in f.items():
        setattr(s, k, v)
    if not f:
        s.version = s.version  # sin cambios en ajustes: no se toca la fila
    flush_checked(
        db,
        fk_error=unprocessable("default_warehouse_id", "INVALID_REFERENCE", "El almacen o condicion de pago no existe"),
    )
    db.refresh(s)
    return settings_out(c, s)


# ------------------------------------------------------------------ ejercicios
def list_fiscal_years(db: Session) -> list[FiscalYearOut]:
    rows = db.execute(select(FiscalYear).order_by(FiscalYear.start_date.desc())).scalars()
    return [FiscalYearOut.model_validate(r) for r in rows]


def create_fiscal_year(p: Principal, data: FiscalYearIn) -> FiscalYearOut:
    if data.end_date <= data.start_date:
        raise unprocessable("end_date", "END_BEFORE_START", "La fecha final debe ser posterior a la inicial")
    fy = FiscalYear(code=data.code, start_date=data.start_date, end_date=data.end_date, status="open")
    p.db.add(fy)
    flush_checked(
        p.db,
        exclusion_error=conflict("OVERLAPPING_FISCAL_YEAR", "El ejercicio se solapa con otro"),
        overrides={"fiscal_years_company_id_code_key": conflict("DUPLICATE", "Ya existe un ejercicio con ese codigo")},
    )
    return FiscalYearOut.model_validate(fy)


# ------------------------------------------------------------------ series
def series_out(db: Session, rows: list[DocumentSeries]) -> list[SeriesOut]:
    years = list(db.execute(select(FiscalYear).order_by(FiscalYear.start_date)).scalars())
    seqs = (
        {
            (s.series_id, s.fiscal_year_id): s.next_number
            for s in db.execute(
                select(DocumentSequence).where(DocumentSequence.series_id.in_([r.id for r in rows]))
            ).scalars()
        }
        if rows
        else {}
    )
    return [
        SeriesOut(
            id=r.id, document_type=r.document_type, code=r.code, prefix=r.prefix, padding=r.padding,
            is_default=r.is_default, is_active=r.is_active, version=r.version,
            next_numbers=[NextNumberOut(fiscal_year_code=y.code, next_number=seqs.get((r.id, y.id), 1)) for y in years],
        )
        for r in rows
    ]  # fmt: skip


def list_series(db: Session, document_type: str | None) -> list[SeriesOut]:
    q = select(DocumentSeries).order_by(DocumentSeries.document_type, DocumentSeries.code)
    if document_type:
        q = q.where(DocumentSeries.document_type == document_type)
    return series_out(db, list(db.execute(q).scalars()))


def _clear_default(db: Session, document_type: str, except_id: uuid.UUID | None) -> None:
    q = select(DocumentSeries).where(DocumentSeries.document_type == document_type, DocumentSeries.is_default.is_(True))
    for other in db.execute(q).scalars():
        if other.id != except_id:
            other.is_default = False
    db.flush()


def create_series(p: Principal, data: SeriesIn) -> SeriesOut:
    db = p.db
    s = DocumentSeries(
        document_type=data.document_type, code=data.code, prefix=data.prefix, padding=data.padding, is_default=False
    )
    db.add(s)
    flush_checked(db)
    first = not db.execute(
        select(func.count())
        .select_from(DocumentSeries)
        .where(
            DocumentSeries.document_type == data.document_type,
            DocumentSeries.id != s.id,
            DocumentSeries.is_default.is_(True),
        )
    ).scalar_one()
    if data.is_default or first:
        _clear_default(db, data.document_type, s.id)
        s.is_default = True
        flush_checked(db)
    return series_out(db, [s])[0]


def update_series(p: Principal, series_id: uuid.UUID, data: SeriesUpdate) -> SeriesOut:
    db = p.db
    s = db.get(DocumentSeries, series_id)
    if s is None:
        raise not_found("Serie")
    check_version(s, data.version)
    if data.prefix is not None or data.padding is not None:
        used = db.execute(
            select(func.count())
            .select_from(DocumentSequence)
            .where(DocumentSequence.series_id == s.id, DocumentSequence.next_number > 1)
        ).scalar_one()
        if used and (
            (data.prefix is not None and data.prefix != s.prefix)
            or (data.padding is not None and data.padding != s.padding)
        ):
            raise conflict("SERIES_IN_USE", "No se cambia el prefijo ni el relleno si ya hay numeros emitidos")
    if data.prefix is not None:
        s.prefix = data.prefix
    if data.padding is not None:
        s.padding = data.padding
    if data.is_active is not None:
        s.is_active = data.is_active
        if not data.is_active:
            s.is_default = False
    if data.is_default:
        if not s.is_active:
            raise conflict("SERIES_INACTIVE", "No se puede predeterminar una serie inactiva")
        _clear_default(db, s.document_type, s.id)
        s.is_default = True
    flush_checked(db)
    return series_out(db, [s])[0]


# ------------------------------------------------------------------ alta de empresa (setup / seed)
def create_company(db: Session, data: CompanyCreate, creator_id: uuid.UUID | None) -> Company:
    """Crea empresa + ajustes + ejercicio del anio actual + series + roles predefinidos.

    Si `creator_id`, el usuario queda como miembro con rol Admin (empresa por defecto solo si no tiene otra).
    """
    from erp.modules.masterdata.models import CompanyCurrency  # evita ciclo de importacion
    from erp.shared.clock import utcnow

    prev = get_ctx(db)
    set_ctx(
        db,
        RequestContext(
            user_id=prev.user_id if prev else creator_id,
            request_id=prev.request_id if prev else None,
            ip=prev.ip if prev else None,
            system=True,
        ),
    )
    a = data.address
    c = Company(
        legal_name=data.legal_name, trade_name=data.trade_name, tax_id=data.tax_id,
        street=a.street if a else None, street2=a.street2 if a else None, city=a.city if a else None,
        postal_code=a.postal_code if a else None, province=a.province if a else None,
        country_code=a.country_code if a else None, base_currency_code=data.base_currency,
        fiscal_year_start_month=data.fiscal_year_start_month, timezone=data.timezone, locale=data.locale,
    )  # fmt: skip
    db.add(c)
    flush_checked(
        db,
        {"ux_companies_tax_id": conflict("DUPLICATE", "Ya existe una empresa con ese NIF")},
        fk_error=unprocessable("base_currency", "UNKNOWN_CURRENCY"),
    )
    ctx = get_ctx(db)
    assert ctx is not None
    ctx.company_id = c.id
    db.add(CompanyCurrency(company_id=c.id, currency_code=data.base_currency, is_enabled=True))
    db.add(CompanySettings(company_id=c.id))
    year = utcnow().year
    db.add(
        FiscalYear(
            company_id=c.id, code=str(year), start_date=date(year, 1, 1), end_date=date(year, 12, 31), status="open"
        )
    )
    for dtype, prefix in SERIES_DEFAULTS:
        db.add(
            DocumentSeries(company_id=c.id, document_type=dtype, code=prefix, prefix=prefix, padding=4, is_default=True)
        )
    codes_known = set(db.execute(select(Permission.code)).scalars())
    admin_role: Role | None = None
    for name, (desc, _pats) in DEFAULT_ROLES.items():
        role = Role(company_id=c.id, name=name, description=desc, is_system=True)
        role.permission_links = [
            RolePermission(company_id=c.id, permission_code=code)
            for code in role_permission_codes(name)
            if code in codes_known
        ]
        db.add(role)
        if name == "Admin":
            admin_role = role
    flush_checked(db)
    if creator_id is not None and admin_role is not None:
        has_default = db.execute(
            select(func.count())
            .select_from(Membership)
            .where(Membership.user_id == creator_id, Membership.is_default.is_(True))
            .execution_options(skip_tenant=True)
        ).scalar_one()
        m = Membership(company_id=c.id, user_id=creator_id, is_default=not has_default, is_active=True)
        db.add(m)
        db.flush()
        db.add(MembershipRole(company_id=c.id, membership_id=m.id, role_id=admin_role.id))
        flush_checked(db)
    if prev is not None:
        set_ctx(db, prev)
    return c
