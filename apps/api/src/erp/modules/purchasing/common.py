"""Utilidades internas de compras: numeracion, ejercicio, instantaneas, progreso de ordenes y sellos."""

import uuid
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from erp.modules.masterdata.models import Product
from erp.modules.purchasing.models import PurchaseOrderLine
from erp.shared.docutil import (
    check_same_fiscal_year as check_same_fiscal_year,
)
from erp.shared.docutil import (
    load_warehouse as load_warehouse,
)
from erp.shared.docutil import (
    new_number as new_number,
)
from erp.shared.docutil import (
    snapshot_for as snapshot_for,
)
from erp.shared.docutil import (
    stamps as stamps,
)
from erp.shared.docutil import (
    sync_lines as sync_lines,
)
from erp.shared.docutil import (
    user_ref as user_ref,
)
from erp.shared.docutil import (
    warehouse_ref as warehouse_ref,
)

ZERO = Decimal(0)
RECEIVABLE_STATES = ("confirmed", "received_partial")
INVOICEABLE_STATES = ("confirmed", "received_partial", "received", "closed")


def drafted_by_order_line(db: Session, order_line_ids: list[uuid.UUID]) -> dict[uuid.UUID, Decimal]:
    """Cantidad ya incluida en facturas de proveedor en borrador (para no ofrecerla dos veces)."""
    from erp.modules.purchasing.models import SupplierInvoice, SupplierInvoiceLine

    if not order_line_ids:
        return {}
    rows = db.execute(
        select(SupplierInvoiceLine.order_line_id, func.sum(SupplierInvoiceLine.quantity))
        .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.invoice_id)
        .where(SupplierInvoiceLine.order_line_id.in_(order_line_ids), SupplierInvoice.status == "draft")
        .group_by(SupplierInvoiceLine.order_line_id)
    ).all()
    return {r[0]: Decimal(r[1]) for r in rows if r[0] is not None}


def order_progress(db: Session, order_ids: list[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str]]:
    """(receipt_status, invoice_status) de cada orden en una sola consulta."""
    if not order_ids:
        return {}
    storable = Product.type == "storable"
    rows = db.execute(
        select(
            PurchaseOrderLine.order_id,
            func.count().label("n"),
            func.coalesce(func.sum(case((storable, 1), else_=0)), 0).label("n_rec"),
            func.coalesce(
                func.sum(case((storable & (PurchaseOrderLine.qty_received >= PurchaseOrderLine.quantity), 1), else_=0)),
                0,
            ).label("n_rec_done"),
            func.coalesce(func.sum(case((storable, PurchaseOrderLine.qty_received), else_=0)), 0).label("q_rec"),
            func.coalesce(
                func.sum(case((PurchaseOrderLine.qty_invoiced >= PurchaseOrderLine.quantity, 1), else_=0)), 0
            ).label("n_inv_done"),
            func.coalesce(func.sum(PurchaseOrderLine.qty_invoiced), 0).label("q_inv"),
        )
        .outerjoin(Product, Product.id == PurchaseOrderLine.product_id)
        .where(PurchaseOrderLine.order_id.in_(order_ids))
        .group_by(PurchaseOrderLine.order_id)
    ).all()
    out: dict[uuid.UUID, tuple[str, str]] = {}
    for r in rows:
        if r.n_rec == 0 or r.n_rec_done == r.n_rec:
            receipt = "received"
        elif r.q_rec > 0:
            receipt = "partial"
        else:
            receipt = "pending"
        invoice = "invoiced" if r.n_inv_done == r.n else ("partial" if r.q_inv > 0 else "pending")
        out[r.order_id] = (receipt, invoice)
    for oid in order_ids:
        out.setdefault(oid, ("pending", "pending"))
    return out
