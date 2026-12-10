"""Utilidades internas de ventas: clientes, lineas, cabecera de salida y recuento de estados."""

import uuid
from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core.models import Membership
from erp.modules.masterdata.models import Partner, Product
from erp.shared.commercial import (
    PartnerSnapshot,
    RelatedDocRef,
    ResolvedLine,
    Totals,
    line_fields,
    totals_for,
    totals_from_rows,
    totals_out,
)
from erp.shared.dbutil import user_refs
from erp.shared.docutil import snapshot_for, stamps, sync_lines
from erp.shared.errors import AppError, FieldError, unprocessable
from erp.shared.ids import uuid7
from erp.shared.money import DocumentTotals, LineResult
from erp.shared.schemas import UserRef

ZERO = Decimal(0)


def load_customer(db: Session, partner_id: uuid.UUID) -> Partner:
    p = db.execute(select(Partner).where(Partner.id == partner_id)).scalar_one_or_none()
    if p is None:
        raise unprocessable("partner_id", "INVALID_REFERENCE", "El tercero no existe")
    if not p.is_customer:
        raise AppError(
            422,
            "PARTNER_NOT_CUSTOMER",
            "El tercero no es cliente",
            errors=[FieldError(field="partner_id", code="PARTNER_NOT_CUSTOMER")],
        )
    if not p.is_active:
        raise AppError(
            422,
            "PARTNER_INACTIVE",
            "El cliente esta inactivo",
            errors=[FieldError(field="partner_id", code="PARTNER_INACTIVE")],
        )
    return p


def check_salesperson(db: Session, user_id: uuid.UUID | None) -> uuid.UUID | None:
    if user_id is None:
        return None
    ok = db.execute(select(Membership.id).where(Membership.user_id == user_id, Membership.is_active.is_(True))).first()
    if ok is None:
        raise unprocessable("salesperson_id", "INVALID_REFERENCE", "El vendedor no existe en la empresa")
    return user_id


def pick_salesperson(
    db: Session, requested: uuid.UUID | None, partner: Partner, current_user: uuid.UUID
) -> uuid.UUID | None:
    return check_salesperson(db, requested) or partner.salesperson_id or current_user


def product_types(db: Session, ids: Sequence[uuid.UUID | None]) -> dict[uuid.UUID, Product]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return {p.id: p for p in db.execute(select(Product).where(Product.id.in_(wanted))).scalars()}


def is_storable(products: dict[uuid.UUID, Product], product_id: uuid.UUID | None) -> bool:
    return bool(product_id and product_id in products and products[product_id].type == "storable")


def user_ref_of(db: Session, uid: uuid.UUID | None) -> UserRef | None:
    return user_refs(db, [uid]).get(uid) if uid else None


def set_lines(
    db: Session,
    doc: Any,
    resolved: list[ResolvedLine],
    *,
    line_cls: type,
    tax_cls: type,
    parent_fk: str,
    extras: Callable[[int], dict[str, Any]] | None = None,
    tax_extras: dict[str, Any] | None = None,
    guard: Callable[[Any], None] | None = None,
) -> DocumentTotals:
    """Reemplazo completo de lineas con calculo de importes (03 §0.1). Devuelve los totales y actualiza la cabecera."""
    totals = totals_for(db, resolved, doc.prices_include_tax)

    def fill(line: Any, r: ResolvedLine, res: LineResult, idx: int) -> None:
        line.line_no = idx
        line.product_id = r.product.id if r.product else None
        line.description = r.description
        line.quantity = r.quantity
        line.uom_id = r.uom.id
        line.unit_price = r.unit_price
        line.discount_pct = r.discount_pct
        line.line_net = res.net
        for k, v in (extras(idx) if extras else {}).items():
            setattr(line, k, v)
        line.taxes = [
            tax_cls(company_id=doc.company_id, tax_id=t.id, tax_name=t.name, tax_rate=t.rate, **(tax_extras or {}))
            for t in r.taxes
        ]

    def create(r: ResolvedLine, res: LineResult, idx: int) -> Any:
        ln = line_cls(id=uuid7(), company_id=doc.company_id, **{parent_fk: doc.id})
        fill(ln, r, res, idx)
        return ln

    def update(ln: Any, r: ResolvedLine, res: LineResult, idx: int) -> None:
        if guard:
            guard(ln)
        fill(ln, r, res, idx)

    sync_lines(db, doc.lines, resolved, totals.lines, create=create, update=update)
    doc.amount_net, doc.amount_tax, doc.amount_total = totals.net, totals.tax, totals.total
    return totals


def header_fields(
    db: Session,
    d: Any,
    *,
    number: str | None,
    date_: date,
    related: list[RelatedDocRef],
    partner_raw: dict[str, Any] | None,
) -> dict[str, Any]:
    """Campos comunes de CommercialDocOut para un documento con `lines` cargadas."""
    t = totals_from_rows(db, d.lines, d.prices_include_tax)
    totals: Totals = totals_out(d.currency_code, t)
    totals.subtotal, totals.tax_total, totals.total = d.amount_net, d.amount_tax, d.amount_total
    snap: PartnerSnapshot = snapshot_for(db, partner_raw, d.partner_id, d.billing_address_id)
    return {
        "id": d.id,
        "number": number,
        "status": d.status,
        "version": d.version,
        "partner_id": d.partner_id,
        "date": date_,
        "currency_code": d.currency_code,
        "exchange_rate": d.exchange_rate,
        "prices_include_tax": d.prices_include_tax,
        "payment_term_id": d.payment_term_id,
        "payment_method_id": d.payment_method_id,
        "invoice_address_id": d.billing_address_id,
        "delivery_address_id": d.delivery_address_id,
        "notes": d.notes,
        "internal_notes": d.internal_notes,
        "partner": snap,
        "totals": totals,
        "related": related,
        **stamps(db, d),
    }


def line_outs(db: Session, d: Any) -> tuple[list[tuple[Any, dict[str, Any]]], DocumentTotals]:
    t = totals_from_rows(db, d.lines, d.prices_include_tax)
    return [(ln, line_fields(ln, res)) for ln, res in zip(d.lines, t.lines, strict=True)], t
