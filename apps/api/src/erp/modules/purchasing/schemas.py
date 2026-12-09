"""Esquemas de compras (docs/03-api.md §5). Importes y cantidades viajan como string decimal."""

import uuid
from datetime import date, datetime
from datetime import date as Date
from typing import Annotated, Literal

from pydantic import Field

from erp.shared.commercial import (
    CommercialDocOut,
    CommercialHeaderIn,
    CommercialHeaderPatch,
    DocListItem,
    DocumentLineIn,
    DocumentLineOut,
    PartnerRef,
    PartnerSnapshot,
    Qty,
    RelatedDocRef,
    WarehouseRef,
)
from erp.shared.schemas import ApiModel, AuditStamp, DecimalStr, LongText, ShortText, StrictIn, VersionIn

ReasonText = Annotated[str, Field(min_length=3, max_length=500)]


class ReasonIn(VersionIn):
    reason: ReasonText


# ------------------------------------------------------------------------------ ordenes de compra
class PurchaseOrderIn(CommercialHeaderIn):
    warehouse_id: uuid.UUID
    expected_date: date | None = None
    lines: Annotated[list[DocumentLineIn], Field(max_length=500)] = []


class PurchaseOrderPatch(CommercialHeaderPatch):
    warehouse_id: uuid.UUID | None = None
    expected_date: date | None = None
    lines: Annotated[list[DocumentLineIn], Field(max_length=500)] | None = None


class PurchaseOrderLineOut(DocumentLineOut):
    qty_received: DecimalStr
    qty_invoiced: DecimalStr
    receivable: bool  # linea con producto almacenable (genera movimiento al recibir)


class PurchaseOrderOut(CommercialDocOut):
    warehouse: WarehouseRef
    expected_date: date | None
    receipt_status: Literal["pending", "partial", "received"]
    invoice_status: Literal["pending", "partial", "invoiced"]
    cancel_reason: str | None
    close_reason: str | None
    lines: list[PurchaseOrderLineOut]


class PurchaseOrderListItem(DocListItem):
    warehouse: WarehouseRef
    expected_date: date | None
    receipt_status: Literal["pending", "partial", "received"]
    invoice_status: Literal["pending", "partial", "invoiced"]


class PendingLine(ApiModel):
    order_line_id: uuid.UUID
    product_id: uuid.UUID | None
    sku: str | None
    description: str
    uom_id: uuid.UUID
    ordered: DecimalStr
    received: DecimalStr
    invoiced: DecimalStr
    pending: DecimalStr


# ------------------------------------------------------------------------------ recepciones
class ReceiptLineIn(StrictIn):
    order_line_id: uuid.UUID
    quantity: Qty


class ReceiptIn(StrictIn):
    order_id: uuid.UUID
    warehouse_id: uuid.UUID | None = None
    date: Date | None = None
    supplier_delivery_note: ShortText | None = None
    notes: LongText | None = None
    lines: Annotated[list[ReceiptLineIn], Field(max_length=500)] | None = None


class ReceiptPatch(VersionIn):
    date: Date | None = None
    supplier_delivery_note: ShortText | None = None
    notes: LongText | None = None
    lines: Annotated[list[ReceiptLineIn], Field(max_length=500)] | None = None


class UomRef(ApiModel):
    id: uuid.UUID
    code: str


class ReceiptProductRef(ApiModel):
    id: uuid.UUID
    sku: str
    name: str


class ReceiptLineOut(ApiModel):
    id: uuid.UUID
    order_line_id: uuid.UUID
    product: ReceiptProductRef
    description: str
    quantity: DecimalStr
    uom: UomRef
    unit_cost: DecimalStr


class ReceiptOut(AuditStamp):
    id: uuid.UUID
    number: str
    status: str
    date: Date
    order: RelatedDocRef
    partner: PartnerSnapshot
    warehouse: WarehouseRef
    supplier_delivery_note: str | None
    notes: str | None
    validated_at: datetime | None = None
    lines: list[ReceiptLineOut]
    related: list[RelatedDocRef]
    version: int


class ReceiptListItem(ApiModel):
    id: uuid.UUID
    number: str
    status: str
    date: Date
    order_id: uuid.UUID
    order_number: str
    partner: PartnerRef
    warehouse: WarehouseRef
    supplier_delivery_note: str | None
    version: int


# ------------------------------------------------------------------------------ facturas de proveedor
class SupplierInvoiceLineIn(DocumentLineIn):
    order_line_id: uuid.UUID | None = None
    receipt_line_id: uuid.UUID | None = None


class DueDateIn(StrictIn):
    due_date: date
    amount: Qty


class SupplierInvoiceIn(CommercialHeaderIn):
    supplier_invoice_number: Annotated[str, Field(min_length=1, max_length=60)]
    due_dates_override: Annotated[list[DueDateIn], Field(max_length=24)] | None = None
    lines: Annotated[list[SupplierInvoiceLineIn], Field(max_length=500)] = []


class SupplierInvoicePatch(CommercialHeaderPatch):
    supplier_invoice_number: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    due_dates_override: Annotated[list[DueDateIn], Field(max_length=24)] | None = None
    lines: Annotated[list[SupplierInvoiceLineIn], Field(max_length=500)] | None = None


class InvoiceSourceLineIn(StrictIn):
    source_line_id: uuid.UUID
    quantity: Qty


class SupplierInvoiceGenerateIn(StrictIn):
    source_type: Literal["order", "receipt"]
    source_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=50)]
    lines: list[InvoiceSourceLineIn] | None = None
    supplier_invoice_number: Annotated[str, Field(min_length=1, max_length=60)]
    date: Date | None = None


class SupplierInvoiceLineOut(DocumentLineOut):
    order_line_id: uuid.UUID | None
    receipt_line_id: uuid.UUID | None


class InstallmentOut(ApiModel):
    due_date: date
    amount: DecimalStr
    amount_paid: DecimalStr


class SeriesRef(ApiModel):
    id: uuid.UUID
    code: str


class SupplierInvoiceOut(CommercialDocOut):
    supplier_invoice_number: str
    internal_number: str | None
    series: SeriesRef | None
    fiscal_year_code: str | None
    due_date: date | None
    confirmed_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    installments: list[InstallmentOut]
    amount_paid: DecimalStr
    amount_residual: DecimalStr
    payment_status: Literal["pending", "partial", "paid", "overdue"]
    lines: list[SupplierInvoiceLineOut]


class SupplierInvoiceListItem(DocListItem):
    supplier_invoice_number: str
    due_date: date | None
    payment_status: Literal["pending", "partial", "paid", "overdue"]
    amount_residual: DecimalStr
