"""Contexto de PDF de documentos de venta (presupuesto, pedido, albaran, factura y rectificativa)."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core.models import Company
from erp.modules.masterdata.models import Uom
from erp.modules.sales.schemas import DeliveryOut, InvoiceOut, OrderOut, QuoteOut
from erp.shared.commercial import DocumentLineOut
from erp.shared.context import get_ctx
from erp.shared.pdf import render_pdf


def _company(db: Session) -> dict[str, Any]:
    ctx = get_ctx(db)
    assert ctx is not None
    c = db.execute(select(Company).where(Company.id == ctx.company_id)).scalar_one()
    parts = [c.street, c.postal_code, c.city]
    return {"legal_name": c.legal_name, "tax_id": c.tax_id, "address": ", ".join(x for x in parts if x)}


def _lines(db: Session, lines: list[DocumentLineOut]) -> list[dict[str, Any]]:
    uoms = {u.id: u.code for u in db.execute(select(Uom)).scalars()}
    return [{**ln.model_dump(), "uom": uoms.get(ln.uom_id)} for ln in lines]


def _base(db: Session, doc: Any, title: str) -> dict[str, Any]:
    return {
        "company": _company(db), "title": title, "number": doc.number, "date": doc.date.strftime("%d/%m/%Y"),
        "partner": doc.partner.model_dump(), "partner_label": "Cliente", "currency": doc.totals.currency_code,
        "notes": doc.notes, "show_prices": True, "extra": [], "totals": doc.totals.model_dump(), "installments": [],
        "watermark": None, "footer": None, "lines": _lines(db, doc.lines),
    }  # fmt: skip


def quote_pdf(db: Session, q: QuoteOut) -> bytes:
    ctx = _base(db, q, "Presupuesto")
    ctx["extra"] = [("Valido hasta", q.valid_until.strftime("%d/%m/%Y"))]
    if q.status == "draft":
        ctx["watermark"] = "BORRADOR"
    return render_pdf(ctx)


def order_pdf(db: Session, o: OrderOut) -> bytes:
    ctx = _base(db, o, "Pedido de venta")
    if o.promised_date:
        ctx["extra"] = [("Entrega prevista", o.promised_date.strftime("%d/%m/%Y"))]
    if o.status == "draft":
        ctx["watermark"] = "BORRADOR"
    return render_pdf(ctx)


def delivery_pdf(db: Session, d: DeliveryOut, order: OrderOut, prices: bool) -> bytes:
    uoms = {x.id: x.code for x in db.execute(select(Uom)).scalars()}
    lines = [
        {"description": ln.description, "quantity": ln.quantity, "uom": uoms.get(ln.uom.id), "unit_price": 0,
         "discount_percent": 0, "line_subtotal": 0}
        for ln in d.lines
    ]  # fmt: skip
    ctx: dict[str, Any] = {
        "company": _company(db), "title": "Albaran de entrega", "number": d.number, "date": d.date.strftime("%d/%m/%Y"),
        "partner": d.partner.model_dump(), "partner_label": "Cliente", "currency": order.totals.currency_code,
        "notes": d.notes, "show_prices": False, "extra": [("Pedido", order.number or "")], "totals": None,
        "installments": [], "watermark": "BORRADOR" if d.status == "draft" else None, "footer": None, "lines": lines,
    }  # fmt: skip
    if prices:
        by_line = {ln.id: ln for ln in order.lines}
        for src, row in zip(d.lines, lines, strict=True):
            ol = by_line[src.order_line_id]
            row.update(
                unit_price=ol.unit_price,
                discount_percent=ol.discount_percent,
                line_subtotal=ol.line_subtotal * src.quantity / ol.quantity,
            )
        ctx["show_prices"] = True
    return render_pdf(ctx)


def invoice_pdf(db: Session, i: InvoiceOut) -> bytes:
    credit = i.type == "credit_note"
    ctx = _base(db, i, "Factura rectificativa" if credit else "Factura")
    ctx["installments"] = [x.model_dump() for x in i.installments]
    extra = []
    if i.rectified_invoice and i.rectified_invoice.number:
        extra.append(("Rectifica a", i.rectified_invoice.number))
    if i.credit_reason:
        extra.append(("Motivo", i.credit_reason))
    if i.due_date and not credit:
        extra.append(("Vencimiento", i.due_date.strftime("%d/%m/%Y")))
    ctx["extra"] = extra
    if i.status == "draft":
        ctx["watermark"] = "BORRADOR"
    return render_pdf(ctx)
