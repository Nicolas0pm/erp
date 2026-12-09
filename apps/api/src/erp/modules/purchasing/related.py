"""Trazabilidad entre documentos de compra (orden <-> recepcion <-> factura <-> movimientos de stock <-> pagos)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.inventory.public import move_refs
from erp.modules.purchasing.models import (
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReceipt,
    PurchaseReceiptLine,
    SupplierInvoice,
    SupplierInvoiceLine,
)
from erp.modules.treasury.models import Payment, PaymentAllocation
from erp.shared.commercial import RelatedDocRef


def order_ref(o: PurchaseOrder) -> RelatedDocRef:
    return RelatedDocRef(type="purchase_order", id=o.id, number=o.number, status=o.status, date=o.order_date)


def receipt_ref(r: PurchaseReceipt) -> RelatedDocRef:
    return RelatedDocRef(type="purchase_receipt", id=r.id, number=r.number, status=r.status, date=r.receipt_date)


def invoice_ref(i: SupplierInvoice) -> RelatedDocRef:
    return RelatedDocRef(type="supplier_invoice", id=i.id, number=i.number, status=i.status, date=i.invoice_date)


def payment_ref(p: Payment) -> RelatedDocRef:
    return RelatedDocRef(type="payment", id=p.id, number=p.number, status=p.status, date=p.payment_date)


def _invoices(db: Session, *conds: Any) -> list[SupplierInvoice]:
    q = (
        select(SupplierInvoice)
        .join(SupplierInvoiceLine, SupplierInvoiceLine.invoice_id == SupplierInvoice.id)
        .outerjoin(PurchaseOrderLine, PurchaseOrderLine.id == SupplierInvoiceLine.order_line_id)
        .where(*conds)
        .distinct()
        .order_by(SupplierInvoice.invoice_date, SupplierInvoice.number)
    )
    return list(db.execute(q).scalars())


def related_of(db: Session, doc_type: str, doc_id: uuid.UUID) -> tuple[list[RelatedDocRef], list[RelatedDocRef]]:
    origin: list[RelatedDocRef] = []
    targets: list[RelatedDocRef] = []
    if doc_type == "purchase_order":
        receipts = db.execute(
            select(PurchaseReceipt).where(PurchaseReceipt.order_id == doc_id).order_by(PurchaseReceipt.number)
        ).scalars()
        targets += [receipt_ref(r) for r in receipts]
        targets += [invoice_ref(i) for i in _invoices(db, PurchaseOrderLine.order_id == doc_id)]
    elif doc_type == "purchase_receipt":
        r = db.get(PurchaseReceipt, doc_id)
        if r is not None:
            o = db.get(PurchaseOrder, r.order_id)
            if o is not None:
                origin.append(order_ref(o))
        inv = (
            select(SupplierInvoice)
            .join(SupplierInvoiceLine, SupplierInvoiceLine.invoice_id == SupplierInvoice.id)
            .join(PurchaseReceiptLine, PurchaseReceiptLine.id == SupplierInvoiceLine.receipt_line_id)
            .where(PurchaseReceiptLine.receipt_id == doc_id)
            .distinct()
            .order_by(SupplierInvoice.invoice_date, SupplierInvoice.number)
        )
        targets += [invoice_ref(i) for i in db.execute(inv).scalars()]
        targets += move_refs(db, "purchase_receipt", doc_id)
    elif doc_type == "supplier_invoice":
        orders = (
            select(PurchaseOrder)
            .join(PurchaseOrderLine, PurchaseOrderLine.order_id == PurchaseOrder.id)
            .join(SupplierInvoiceLine, SupplierInvoiceLine.order_line_id == PurchaseOrderLine.id)
            .where(SupplierInvoiceLine.invoice_id == doc_id)
            .distinct()
            .order_by(PurchaseOrder.number)
        )
        origin += [order_ref(o) for o in db.execute(orders).scalars()]
        recs = (
            select(PurchaseReceipt)
            .join(PurchaseReceiptLine, PurchaseReceiptLine.receipt_id == PurchaseReceipt.id)
            .join(SupplierInvoiceLine, SupplierInvoiceLine.receipt_line_id == PurchaseReceiptLine.id)
            .where(SupplierInvoiceLine.invoice_id == doc_id)
            .distinct()
            .order_by(PurchaseReceipt.number)
        )
        origin += [receipt_ref(r) for r in db.execute(recs).scalars()]
        pays = (
            select(Payment)
            .join(PaymentAllocation, PaymentAllocation.payment_id == Payment.id)
            .where(PaymentAllocation.supplier_invoice_id == doc_id)
            .distinct()
            .order_by(Payment.number)
        )
        targets += [payment_ref(p) for p in db.execute(pays).scalars()]
    elif doc_type == "payment":
        invs = (
            select(SupplierInvoice)
            .join(PaymentAllocation, PaymentAllocation.supplier_invoice_id == SupplierInvoice.id)
            .where(PaymentAllocation.payment_id == doc_id)
            .distinct()
            .order_by(SupplierInvoice.number)
        )
        origin += [invoice_ref(i) for i in db.execute(invs).scalars()]
    return origin, targets
