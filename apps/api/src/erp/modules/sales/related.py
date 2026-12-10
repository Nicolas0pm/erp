"""Trazabilidad de documentos de venta (presupuesto <-> pedido <-> albaran <-> factura <-> cobro <-> movimientos)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.inventory.public import move_refs
from erp.modules.sales.models import (
    SalesDelivery,
    SalesDeliveryLine,
    SalesInvoice,
    SalesInvoiceLine,
    SalesOrder,
    SalesOrderLine,
    SalesQuote,
)
from erp.modules.treasury.models import Payment, PaymentAllocation
from erp.shared.commercial import RelatedDocRef


def quote_ref(q: SalesQuote) -> RelatedDocRef:
    return RelatedDocRef(type="sales_quote", id=q.id, number=q.number, status=q.status, date=q.quote_date)


def order_ref(o: SalesOrder) -> RelatedDocRef:
    return RelatedDocRef(type="sales_order", id=o.id, number=o.number, status=o.status, date=o.order_date)


def delivery_ref(d: SalesDelivery) -> RelatedDocRef:
    return RelatedDocRef(type="sales_delivery", id=d.id, number=d.number, status=d.status, date=d.delivery_date)


def invoice_ref(i: SalesInvoice) -> RelatedDocRef:
    t = "sales_credit_note" if i.invoice_type == "credit_note" else "sales_invoice"
    return RelatedDocRef(type=t, id=i.id, number=i.number, status=i.status, date=i.invoice_date)


def payment_ref(p: Payment) -> RelatedDocRef:
    return RelatedDocRef(type="payment", id=p.id, number=p.number, status=p.status, date=p.payment_date)


def related_of(db: Session, doc_type: str, doc_id: uuid.UUID) -> tuple[list[RelatedDocRef], list[RelatedDocRef]]:
    origin: list[RelatedDocRef] = []
    targets: list[RelatedDocRef] = []
    if doc_type == "sales_quote":
        targets += [order_ref(o) for o in db.execute(select(SalesOrder).where(SalesOrder.quote_id == doc_id)).scalars()]
    elif doc_type == "sales_order":
        o = db.get(SalesOrder, doc_id)
        if o is not None and o.quote_id:
            q = db.get(SalesQuote, o.quote_id)
            if q:
                origin.append(quote_ref(q))
        targets += [
            delivery_ref(d)
            for d in db.execute(
                select(SalesDelivery).where(SalesDelivery.order_id == doc_id).order_by(SalesDelivery.number)
            ).scalars()
        ]
        inv = (
            select(SalesInvoice)
            .join(SalesInvoiceLine, SalesInvoiceLine.invoice_id == SalesInvoice.id)
            .join(SalesOrderLine, SalesOrderLine.id == SalesInvoiceLine.order_line_id)
            .where(SalesOrderLine.order_id == doc_id)
            .distinct()
            .order_by(SalesInvoice.invoice_date, SalesInvoice.number)
        )
        targets += [invoice_ref(i) for i in db.execute(inv).scalars()]
    elif doc_type == "sales_delivery":
        d = db.get(SalesDelivery, doc_id)
        if d is not None:
            o = db.get(SalesOrder, d.order_id)
            if o:
                origin.append(order_ref(o))
        inv = (
            select(SalesInvoice)
            .join(SalesInvoiceLine, SalesInvoiceLine.invoice_id == SalesInvoice.id)
            .join(SalesDeliveryLine, SalesDeliveryLine.id == SalesInvoiceLine.delivery_line_id)
            .where(SalesDeliveryLine.delivery_id == doc_id)
            .distinct()
            .order_by(SalesInvoice.invoice_date, SalesInvoice.number)
        )
        targets += [invoice_ref(i) for i in db.execute(inv).scalars()]
        targets += move_refs(db, "sales_delivery", doc_id)
    elif doc_type in ("sales_invoice", "sales_credit_note"):
        i = db.get(SalesInvoice, doc_id)
        if i is not None and i.rectified_invoice_id:
            orig = db.get(SalesInvoice, i.rectified_invoice_id)
            if orig:
                origin.append(invoice_ref(orig))
        ords = (
            select(SalesOrder)
            .join(SalesOrderLine, SalesOrderLine.order_id == SalesOrder.id)
            .join(SalesInvoiceLine, SalesInvoiceLine.order_line_id == SalesOrderLine.id)
            .where(SalesInvoiceLine.invoice_id == doc_id)
            .distinct()
            .order_by(SalesOrder.number)
        )
        origin += [order_ref(o) for o in db.execute(ords).scalars()]
        dels = (
            select(SalesDelivery)
            .join(SalesDeliveryLine, SalesDeliveryLine.delivery_id == SalesDelivery.id)
            .join(SalesInvoiceLine, SalesInvoiceLine.delivery_line_id == SalesDeliveryLine.id)
            .where(SalesInvoiceLine.invoice_id == doc_id)
            .distinct()
            .order_by(SalesDelivery.number)
        )
        origin += [delivery_ref(d) for d in db.execute(dels).scalars()]
        pays = (
            select(Payment)
            .join(PaymentAllocation, PaymentAllocation.payment_id == Payment.id)
            .where(PaymentAllocation.sales_invoice_id == doc_id)
            .distinct()
            .order_by(Payment.number)
        )
        targets += [payment_ref(p) for p in db.execute(pays).scalars()]
        targets += [
            invoice_ref(c)
            for c in db.execute(
                select(SalesInvoice)
                .where(SalesInvoice.rectified_invoice_id == doc_id)
                .order_by(SalesInvoice.invoice_date)
            ).scalars()
        ]
    elif doc_type == "payment":
        invs = (
            select(SalesInvoice)
            .join(PaymentAllocation, PaymentAllocation.sales_invoice_id == SalesInvoice.id)
            .where(PaymentAllocation.payment_id == doc_id)
            .distinct()
            .order_by(SalesInvoice.number)
        )
        origin += [invoice_ref(i) for i in db.execute(invs).scalars()]
    return origin, targets
