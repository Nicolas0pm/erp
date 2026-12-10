"""Trazabilidad entre documentos (docs/03-api.md §1.7): `GET /documents/{type}/{id}/related`."""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends

from erp.modules.inventory.models import InventoryAdjustment
from erp.modules.inventory.public import move_refs
from erp.modules.purchasing import related as rel
from erp.modules.purchasing.models import PurchaseOrder, PurchaseReceipt, SupplierInvoice
from erp.modules.sales import related as srel
from erp.modules.sales.models import SalesDelivery, SalesInvoice, SalesOrder, SalesQuote
from erp.modules.treasury.models import Payment
from erp.shared.commercial import RelatedDocRef
from erp.shared.errors import forbidden, not_found
from erp.shared.schemas import ApiModel
from erp.shared.security import Principal, require_any

router = APIRouter(tags=["documents"])
DocType = Literal[
    "purchase_order",
    "purchase_receipt",
    "supplier_invoice",
    "inventory_adjustment",
    "payment",
    "sales_quote",
    "sales_order",
    "sales_delivery",
    "sales_invoice",
    "sales_credit_note",
]
VIEW_PERMISSION: dict[str, str] = {
    "purchase_order": "purchasing.order.view",
    "purchase_receipt": "purchasing.receipt.view",
    "supplier_invoice": "purchasing.invoice.view",
    "inventory_adjustment": "inventory.adjustment.view",
    "payment": "treasury.payment.view",
    "sales_quote": "sales.quote.view",
    "sales_order": "sales.order.view",
    "sales_delivery": "sales.delivery.view",
    "sales_invoice": "sales.invoice.view",
    "sales_credit_note": "sales.invoice.view",
}
AnyView = Annotated[Principal, Depends(require_any(*VIEW_PERMISSION.values()))]


class RelatedOut(ApiModel):
    origin: list[RelatedDocRef]
    targets: list[RelatedDocRef]


@router.get("/documents/{doc_type}/{doc_id}/related", response_model=RelatedOut, summary="Documentos relacionados")
def related(doc_type: DocType, doc_id: uuid.UUID, p: AnyView) -> RelatedOut:
    if not p.has(VIEW_PERMISSION[doc_type]):
        raise forbidden("PERMISSION_DENIED", "No tienes permiso para ver este tipo de documento")
    db = p.db
    if doc_type == "inventory_adjustment":
        if db.get(InventoryAdjustment, doc_id) is None:
            raise not_found("Documento")
        return RelatedOut(origin=[], targets=move_refs(db, "inventory_adjustment", doc_id))
    models: dict[str, Any] = {
        "purchase_order": PurchaseOrder,
        "purchase_receipt": PurchaseReceipt,
        "supplier_invoice": SupplierInvoice,
        "payment": Payment,
        "sales_quote": SalesQuote,
        "sales_order": SalesOrder,
        "sales_delivery": SalesDelivery,
        "sales_invoice": SalesInvoice,
        "sales_credit_note": SalesInvoice,
    }
    if db.get(models[doc_type], doc_id) is None:
        raise not_found("Documento")
    if doc_type.startswith("sales_"):
        origin, targets = srel.related_of(db, doc_type, doc_id)
    elif doc_type == "payment":
        origin, targets = rel.related_of(db, doc_type, doc_id)
        o2, t2 = srel.related_of(db, doc_type, doc_id)
        origin, targets = origin + o2, targets + t2
    else:
        origin, targets = rel.related_of(db, doc_type, doc_id)
    return RelatedOut(origin=origin, targets=targets)
