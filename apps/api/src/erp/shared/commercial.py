"""Piezas comunes de documentos comerciales (docs/03-api.md §0.1 y §0.2): esquemas de linea y totales,
resolucion de lineas (producto, unidad, impuestos), calculo de importes, instantanea de tercero y vencimientos.

Las usan compras (ordenes, facturas de proveedor) y, mas adelante, ventas.
"""

import calendar
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from datetime import date as Date
from decimal import Decimal
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core.models import Company, CompanySettings, Currency
from erp.modules.masterdata.models import (
    Partner,
    PartnerAddress,
    PaymentTerm,
    Product,
    Tax,
    Uom,
)
from erp.shared.clock import utcnow
from erp.shared.context import get_ctx
from erp.shared.errors import AppError, FieldError, unprocessable
from erp.shared.money import (
    DocumentTotals,
    LineInput,
    TaxRef,
    compute_totals,
    quantize,
)
from erp.shared.schemas import (
    AddressOut,
    ApiModel,
    AuditStamp,
    CurrencyCode,
    DecimalStr,
    LongText,
    StrictIn,
    VersionIn,
)

ZERO = Decimal(0)
Qty = Annotated[DecimalStr, Field(gt=0, max_digits=18, decimal_places=6)]
Price = Annotated[DecimalStr, Field(ge=0, max_digits=19, decimal_places=6)]
Percent = Annotated[DecimalStr, Field(ge=0, le=100, max_digits=9, decimal_places=4)]


# ------------------------------------------------------------------------------ esquemas
class DocumentLineIn(StrictIn):
    id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    description: Annotated[str, Field(min_length=1, max_length=500)] | None = None
    quantity: Qty
    uom_id: uuid.UUID | None = None
    unit_price: Price
    discount_percent: Percent = Decimal(0)
    tax_ids: list[uuid.UUID] | None = None
    sequence: int = 0


class TaxLineOut(ApiModel):
    tax_id: uuid.UUID
    name: str
    rate: DecimalStr


class DocumentLineOut(ApiModel):
    id: uuid.UUID
    product_id: uuid.UUID | None
    description: str
    quantity: DecimalStr
    uom_id: uuid.UUID
    unit_price: DecimalStr
    discount_percent: DecimalStr
    tax_ids: list[uuid.UUID]
    sequence: int
    line_subtotal: DecimalStr
    line_total: DecimalStr
    taxes: list[TaxLineOut]


class TaxBreakdownOut(ApiModel):
    tax_id: uuid.UUID
    name: str
    rate: DecimalStr
    base: DecimalStr
    amount: DecimalStr


class Totals(ApiModel):
    currency_code: str
    subtotal: DecimalStr
    tax_total: DecimalStr
    total: DecimalStr
    tax_breakdown: list[TaxBreakdownOut]


class PartnerSnapshot(ApiModel):
    partner_id: uuid.UUID
    code: str
    name: str
    tax_id: str | None
    address: AddressOut | None


class RelatedDocRef(ApiModel):
    type: str
    id: uuid.UUID
    number: str | None
    status: str
    date: Date


class PartnerRef(ApiModel):
    id: uuid.UUID
    code: str
    name: str


class WarehouseRef(ApiModel):
    id: uuid.UUID
    code: str
    name: str


class ProductRef(ApiModel):
    id: uuid.UUID
    sku: str
    name: str
    uom_code: str


class UomRef(ApiModel):
    id: uuid.UUID
    code: str


class CommercialHeaderIn(StrictIn):
    """Cabecera comun (03 §0.2) sin lineas: cada documento declara las suyas (con campos extra de enlace)."""

    partner_id: uuid.UUID
    date: Date | None = None
    currency_code: CurrencyCode | None = None
    exchange_rate: DecimalStr | None = None  # F1: ignorado (=1)
    prices_include_tax: bool | None = None
    payment_term_id: uuid.UUID | None = None
    payment_method_id: uuid.UUID | None = None
    invoice_address_id: uuid.UUID | None = None
    delivery_address_id: uuid.UUID | None = None
    notes: LongText | None = None
    internal_notes: LongText | None = None


class CommercialHeaderPatch(VersionIn):
    """Cabecera parcial: solo se aplican los campos enviados (`model_fields_set`)."""

    partner_id: uuid.UUID | None = None
    date: Date | None = None
    currency_code: CurrencyCode | None = None
    exchange_rate: DecimalStr | None = None
    prices_include_tax: bool | None = None
    payment_term_id: uuid.UUID | None = None
    payment_method_id: uuid.UUID | None = None
    invoice_address_id: uuid.UUID | None = None
    delivery_address_id: uuid.UUID | None = None
    notes: LongText | None = None
    internal_notes: LongText | None = None


class CommercialDocOut(AuditStamp):
    id: uuid.UUID
    number: str | None
    status: str
    version: int
    partner_id: uuid.UUID
    date: Date
    currency_code: str
    exchange_rate: DecimalStr
    prices_include_tax: bool
    payment_term_id: uuid.UUID | None
    payment_method_id: uuid.UUID | None
    invoice_address_id: uuid.UUID | None
    delivery_address_id: uuid.UUID | None
    notes: str | None
    internal_notes: str | None
    partner: PartnerSnapshot
    totals: Totals
    related: list[RelatedDocRef]


class DocListItem(ApiModel):
    id: uuid.UUID
    number: str | None
    status: str
    date: Date
    partner: PartnerRef
    total: DecimalStr
    currency_code: str
    version: int


# ------------------------------------------------------------------------------ contexto de la empresa
@dataclass(frozen=True)
class CompanyDocContext:
    company_id: uuid.UUID
    base_currency: str
    decimals: int
    tax_rounding: str
    default_prices_include_tax: bool
    timezone: str


def doc_context(db: Session) -> CompanyDocContext:
    ctx = get_ctx(db)
    assert ctx is not None and ctx.company_id is not None
    cached: CompanyDocContext | None = db.info.get("_doc_ctx")
    if cached is not None and cached.company_id == ctx.company_id:
        return cached
    company = db.execute(select(Company).where(Company.id == ctx.company_id)).scalar_one()
    decimals = db.execute(select(Currency.decimals).where(Currency.code == company.base_currency_code)).scalar_one()
    st = db.execute(select(CompanySettings).where(CompanySettings.company_id == ctx.company_id)).scalar_one()
    out = CompanyDocContext(
        company.id,
        company.base_currency_code,
        int(decimals),
        st.tax_rounding,
        st.default_prices_include_tax,
        company.timezone,
    )
    db.info["_doc_ctx"] = out
    return out


def today(db: Session) -> date:
    return utcnow().astimezone(ZoneInfo(doc_context(db).timezone)).date()


def check_currency(db: Session, currency_code: str | None) -> None:
    """F1: solo moneda base (422 CURRENCY_NOT_SUPPORTED)."""
    if currency_code is not None and currency_code != doc_context(db).base_currency:
        raise unprocessable("currency_code", "CURRENCY_NOT_SUPPORTED", "En esta fase solo se admite la moneda base")


# ------------------------------------------------------------------------------ terceros
def load_supplier(db: Session, partner_id: uuid.UUID) -> Partner:
    p = db.execute(select(Partner).where(Partner.id == partner_id)).scalar_one_or_none()
    if p is None:
        raise unprocessable("partner_id", "INVALID_REFERENCE", "El tercero no existe")
    if not p.is_supplier:
        raise AppError(
            422,
            "PARTNER_NOT_SUPPLIER",
            "El tercero no es proveedor",
            errors=[FieldError(field="partner_id", code="PARTNER_NOT_SUPPLIER")],
        )
    if not p.is_active:
        raise unprocessable("partner_id", "PARTNER_INACTIVE", "El proveedor esta inactivo")
    return p


def check_address(db: Session, partner_id: uuid.UUID, address_id: uuid.UUID | None, field: str) -> None:
    if address_id is None:
        return
    ok = db.execute(
        select(PartnerAddress.id).where(PartnerAddress.id == address_id, PartnerAddress.partner_id == partner_id)
    ).first()
    if ok is None:
        raise unprocessable(field, "INVALID_REFERENCE", "La direccion no pertenece al tercero")


def default_billing_address(db: Session, partner_id: uuid.UUID) -> uuid.UUID | None:
    q = (
        select(PartnerAddress.id)
        .where(PartnerAddress.partner_id == partner_id, PartnerAddress.type == "billing")
        .order_by(PartnerAddress.is_default.desc(), PartnerAddress.created_at)
        .limit(1)
    )
    return db.execute(q).scalar_one_or_none()


def partner_snapshot(db: Session, partner: Partner, address_id: uuid.UUID | None) -> dict[str, Any]:
    addr = db.get(PartnerAddress, address_id) if address_id else None
    if addr is None:
        aid = default_billing_address(db, partner.id)
        addr = db.get(PartnerAddress, aid) if aid else None
    address = (
        {
            "street": addr.street,
            "street2": addr.street2,
            "city": addr.city,
            "postal_code": addr.postal_code,
            "province": addr.province,
            "country_code": addr.country_code,
        }
        if addr
        else None
    )
    return {
        "partner_id": str(partner.id),
        "code": partner.code,
        "name": partner.name,
        "tax_id": partner.tax_id,
        "address": address,
    }


def snapshot_out(raw: dict[str, Any]) -> PartnerSnapshot:
    return PartnerSnapshot.model_validate(raw)


# ------------------------------------------------------------------------------ lineas
@dataclass
class ResolvedLine:
    id: uuid.UUID | None
    product: Product | None
    uom: Uom
    description: str
    quantity: Decimal
    unit_price: Decimal
    discount_pct: Decimal
    taxes: tuple[TaxRef, ...]
    sequence: int


def _err(i: int, field: str, code: str, detail: str | None = None) -> AppError:
    return AppError(
        422,
        "VALIDATION_ERROR",
        detail or "Hay un error en las lineas",
        errors=[FieldError(field=f"lines[{i}].{field}", code=code)],
    )


def resolve_lines(db: Session, lines: Sequence[DocumentLineIn], *, scope: str = "purchase") -> list[ResolvedLine]:
    """Valida producto, unidad e impuestos de cada linea y aplica los valores por defecto del producto."""
    from sqlalchemy.orm import selectinload

    product_ids = {ln.product_id for ln in lines if ln.product_id}
    products = {
        p.id: p
        for p in db.execute(select(Product).where(Product.id.in_(product_ids)).options(selectinload(Product.tax_links)))
        .scalars()
        .all()
    }
    uom_ids = {ln.uom_id for ln in lines if ln.uom_id} | {
        u for p in products.values() for u in (p.uom_id, p.purchase_uom_id) if u
    }
    uoms = {u.id: u for u in db.execute(select(Uom).where(Uom.id.in_(uom_ids))).scalars()}
    tax_ids = {t for ln in lines if ln.tax_ids for t in ln.tax_ids} | {
        t for p in products.values() for t in p.tax_ids(scope)
    }
    taxes = {t.id: t for t in db.execute(select(Tax).where(Tax.id.in_(tax_ids))).scalars()}

    out: list[ResolvedLine] = []
    for i, ln in enumerate(lines):
        product = products.get(ln.product_id) if ln.product_id else None
        if ln.product_id and product is None:
            raise _err(i, "product_id", "INVALID_REFERENCE", "El producto no existe")
        if product is not None and not product.is_active:
            raise _err(i, "product_id", "PRODUCT_INACTIVE", "El producto esta inactivo")
        uom_id = ln.uom_id
        if uom_id is None and product is not None:
            uom_id = (product.purchase_uom_id or product.uom_id) if scope == "purchase" else product.uom_id
        if uom_id is None:
            raise _err(i, "uom_id", "REQUIRED")
        uom = uoms.get(uom_id)
        if uom is None:
            raise _err(i, "uom_id", "INVALID_REFERENCE", "La unidad no existe")
        if product is not None:
            base = uoms[product.uom_id]
            if uom.category_id != base.category_id:
                raise _err(i, "uom_id", "UOM_CATEGORY_MISMATCH", "La unidad no es de la categoria del producto")
        description = ln.description or (product.name if product else None)
        if not description:
            raise _err(i, "description", "REQUIRED")
        wanted = ln.tax_ids if ln.tax_ids is not None else (product.tax_ids(scope) if product else [])
        refs: list[TaxRef] = []
        for tid in dict.fromkeys(wanted):
            t = taxes.get(tid)
            if t is None:
                raise _err(i, "tax_ids", "INVALID_REFERENCE", "El impuesto no existe")
            if t.scope != scope:
                raise _err(i, "tax_ids", "TAX_SCOPE_MISMATCH", "El impuesto no es del ambito del documento")
            refs.append(TaxRef(t.id, t.name, t.rate))
        out.append(
            ResolvedLine(
                ln.id,
                product,
                uom,
                description,
                ln.quantity,
                ln.unit_price,
                ln.discount_percent,
                tuple(refs),
                ln.sequence or i + 1,
            )
        )
    return out


def totals_for(db: Session, lines: Sequence[ResolvedLine], prices_include_tax: bool) -> DocumentTotals:
    c = doc_context(db)
    return compute_totals(
        [LineInput(ln.quantity, ln.unit_price, ln.discount_pct, ln.taxes) for ln in lines],
        prices_include_tax=prices_include_tax,
        tax_rounding=c.tax_rounding,
        places=c.decimals,
    )


def uom_factor(line_uom: Uom, base_uom: Uom) -> Decimal:
    """Unidades base por unidad de la linea (misma categoria)."""
    return line_uom.ratio / base_uom.ratio


def totals_out(currency_code: str, t: DocumentTotals) -> Totals:
    return Totals(
        currency_code=currency_code,
        subtotal=t.net,
        tax_total=t.tax,
        total=t.total,
        tax_breakdown=[
            TaxBreakdownOut(tax_id=b.tax.id, name=b.tax.name, rate=b.tax.rate, base=b.base, amount=b.amount)
            for b in t.breakdown
        ],
    )


# ------------------------------------------------------------------------------ vencimientos
def build_installments(
    db: Session, term_id: uuid.UUID | None, invoice_date: date, total: Decimal
) -> list[tuple[date, Decimal]]:
    """Reparte el total segun la condicion de pago (porcentaje, dias, fin de mes). Sin condicion: al contado."""
    places = doc_context(db).decimals
    if total <= 0:
        return []
    term = db.execute(select(PaymentTerm).where(PaymentTerm.id == term_id)).scalar_one_or_none() if term_id else None
    if term is None or not term.lines:
        return [(invoice_date, total)]
    rows: list[tuple[date, Decimal]] = []
    acc = ZERO
    lines = sorted(term.lines, key=lambda x: x.seq)
    for idx, ln in enumerate(lines):
        amount = total - acc if idx == len(lines) - 1 else quantize(total * ln.percentage / 100, places)
        acc += amount
        due = invoice_date + timedelta(days=ln.days)
        if ln.end_of_month:
            due = date(due.year, due.month, calendar.monthrange(due.year, due.month)[1])
        if amount > 0:
            rows.append((due, amount))
    merged: dict[date, Decimal] = {}
    for due, amount in rows:
        merged[due] = merged.get(due, ZERO) + amount
    return sorted(merged.items())


# ------------------------------------------------------------------------------ referencias y salida
def check_payment_refs(db: Session, term_id: uuid.UUID | None, method_id: uuid.UUID | None) -> None:
    from erp.modules.masterdata.models import PaymentMethod

    if term_id is not None and db.get(PaymentTerm, term_id) is None:
        raise unprocessable("payment_term_id", "INVALID_REFERENCE", "La condicion de pago no existe")
    if method_id is not None and db.get(PaymentMethod, method_id) is None:
        raise unprocessable("payment_method_id", "INVALID_REFERENCE", "El metodo de pago no existe")


def totals_from_rows(db: Session, rows: Sequence[Any], prices_include_tax: bool) -> DocumentTotals:
    """Recalcula con los datos guardados (cantidad, precio, descuento e instantanea de impuestos de cada linea)."""
    c = doc_context(db)
    return compute_totals(
        [
            LineInput(
                r.quantity,
                r.unit_price,
                r.discount_pct,
                tuple(TaxRef(t.tax_id, t.tax_name, t.tax_rate) for t in r.taxes),
            )
            for r in rows
        ],
        prices_include_tax=prices_include_tax,
        tax_rounding=c.tax_rounding,
        places=c.decimals,
    )


def line_fields(row: Any, res: Any) -> dict[str, Any]:
    """Campos de DocumentLineOut a partir de una fila guardada y su resultado de calculo."""
    return {
        "id": row.id,
        "product_id": row.product_id,
        "description": row.description,
        "quantity": row.quantity,
        "uom_id": row.uom_id,
        "unit_price": row.unit_price,
        "discount_percent": row.discount_pct,
        "tax_ids": [t.tax_id for t in row.taxes],
        "sequence": row.line_no,
        "line_subtotal": row.line_net,
        "line_total": res.total,
        "taxes": [TaxLineOut(tax_id=t.tax_id, name=t.tax_name, rate=t.tax_rate) for t in row.taxes],
    }


def load_settings_warehouse(db: Session) -> uuid.UUID | None:
    """Almacen por defecto de la empresa (ajustes), si existe."""
    ctx = get_ctx(db)
    assert ctx is not None and ctx.company_id is not None
    return db.execute(
        select(CompanySettings.default_warehouse_id).where(CompanySettings.company_id == ctx.company_id)
    ).scalar_one_or_none()
