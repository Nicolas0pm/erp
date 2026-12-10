"""Esquemas de ventas (docs/03-api.md §4). Importes y cantidades viajan como string decimal."""

import uuid
from datetime import date as Date
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field

from erp.shared.commercial import (
    CommercialDocOut,
    CommercialHeaderIn,
    CommercialHeaderPatch,
    DocListItem,
    DocumentLineIn,
    DocumentLineOut,
    PartnerSnapshot,
    ProductRef,
    Qty,
    RelatedDocRef,
    UomRef,
    WarehouseRef,
)
from erp.shared.schemas import ApiModel, AuditStamp, DecimalStr, LongText, StrictIn, UserRef, VersionIn

Reason = Annotated[str, Field(min_length=3, max_length=500)]
Lines = Annotated[list[DocumentLineIn], Field(max_length=500)]


class ReasonIn(VersionIn):
    reason: Reason


# ------------------------------------------------------------------------------ presupuestos
class QuoteIn(CommercialHeaderIn):
    valid_until: Date
    salesperson_id: uuid.UUID | None = None
    lines: Lines = []


class QuotePatch(CommercialHeaderPatch):
    valid_until: Date | None = None
    salesperson_id: uuid.UUID | None = None
    lines: Lines | None = None


class QuoteRejectIn(VersionIn):
    reason: Annotated[str, Field(max_length=500)] | None = None


class QuoteReopenIn(VersionIn):
    valid_until: Date


class QuoteConvertIn(VersionIn):
    warehouse_id: uuid.UUID | None = None
    promised_date: Date | None = None


class QuoteOut(CommercialDocOut):
    valid_until: Date
    effective_status: str
    order_id: uuid.UUID | None
    reject_reason: str | None
    salesperson: UserRef | None
    lines: list[DocumentLineOut]


class QuoteListItem(DocListItem):
    valid_until: Date
    effective_status: str
    salesperson: UserRef | None


# ------------------------------------------------------------------------------ pedidos
class OrderIn(CommercialHeaderIn):
    warehouse_id: uuid.UUID
    promised_date: Date | None = None
    salesperson_id: uuid.UUID | None = None
    lines: Lines = []


class OrderPatch(CommercialHeaderPatch):
    warehouse_id: uuid.UUID | None = None
    promised_date: Date | None = None
    salesperson_id: uuid.UUID | None = None
    lines: Lines | None = None


class OrderLineOut(DocumentLineOut):
    qty_delivered: DecimalStr
    qty_invoiced: DecimalStr
    qty_reserved: DecimalStr  # en la unidad de la linea
    quote_line_id: uuid.UUID | None
    deliverable: bool  # producto almacenable


class OrderOut(CommercialDocOut):
    warehouse: WarehouseRef
    promised_date: Date | None
    quote_id: uuid.UUID | None
    delivery_status: Literal["pending", "partial", "delivered"]
    invoice_status: Literal["pending", "partial", "invoiced"]
    cancel_reason: str | None
    salesperson: UserRef | None
    lines: list[OrderLineOut]


class OrderListItem(DocListItem):
    warehouse: WarehouseRef
    promised_date: Date | None
    delivery_status: Literal["pending", "partial", "delivered"]
    invoice_status: Literal["pending", "partial", "invoiced"]
    salesperson: UserRef | None


class OrderPendingLine(ApiModel):
    order_line_id: uuid.UUID
    product_id: uuid.UUID | None
    sku: str | None
    description: str
    uom_id: uuid.UUID
    ordered: DecimalStr
    delivered: DecimalStr
    invoiced: DecimalStr
    pending: DecimalStr
    reserved: DecimalStr


# ------------------------------------------------------------------------------ albaranes
class DeliveryLineIn(StrictIn):
    order_line_id: uuid.UUID
    quantity: Qty


class DeliveryIn(StrictIn):
    order_id: uuid.UUID
    warehouse_id: uuid.UUID | None = None
    date: Date | None = None
    notes: LongText | None = None
    lines: Annotated[list[DeliveryLineIn], Field(max_length=500)] | None = None


class DeliveryPatch(VersionIn):
    date: Date | None = None
    notes: LongText | None = None
    lines: Annotated[list[DeliveryLineIn], Field(max_length=500)] | None = None


class DeliveryLineOut(ApiModel):
    id: uuid.UUID
    order_line_id: uuid.UUID
    product: ProductRef
    description: str
    quantity: DecimalStr
    uom: UomRef
    unit_cost: DecimalStr | None = None  # tras validar y con masterdata.product.view_cost


class DeliveryOut(AuditStamp):
    id: uuid.UUID
    number: str
    status: str
    date: Date
    order: RelatedDocRef
    partner: PartnerSnapshot
    warehouse: WarehouseRef
    notes: str | None
    validated_at: datetime | None
    lines: list[DeliveryLineOut]
    related: list[RelatedDocRef]
    version: int


class DeliveryListItem(ApiModel):
    id: uuid.UUID
    number: str
    status: str
    date: Date
    order_id: uuid.UUID
    order_number: str
    partner_id: uuid.UUID
    partner_name: str
    warehouse: WarehouseRef
    version: int


# ------------------------------------------------------------------------------ facturas
class InvoiceLineIn(DocumentLineIn):
    order_line_id: uuid.UUID | None = None
    delivery_line_id: uuid.UUID | None = None


class InvoiceIn(CommercialHeaderIn):
    due_date_override: Date | None = None
    salesperson_id: uuid.UUID | None = None
    lines: Annotated[list[InvoiceLineIn], Field(max_length=500)] = []


class InvoicePatch(CommercialHeaderPatch):
    due_date_override: Date | None = None
    salesperson_id: uuid.UUID | None = None
    lines: Annotated[list[InvoiceLineIn], Field(max_length=500)] | None = None


class InvoiceSourceLineIn(StrictIn):
    source_line_id: uuid.UUID
    quantity: Qty


class InvoiceGenerateIn(StrictIn):
    source_type: Literal["order", "delivery"]
    source_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=50)]
    invoice_policy: Literal["delivered", "ordered"] = "delivered"
    lines: list[InvoiceSourceLineIn] | None = None
    group_by_customer: bool = False
    date: Date | None = None


class ConfirmInvoiceIn(VersionIn):
    series_id: uuid.UUID | None = None  # el borrador no guarda serie (CHECK del esquema): se elige al confirmar


class CreditNoteLineIn(StrictIn):
    invoice_line_id: uuid.UUID
    quantity: Qty
    unit_price: Annotated[DecimalStr, Field(ge=0, max_digits=19, decimal_places=6)] | None = None


class CreditNoteIn(StrictIn):
    reason: Reason
    mode: Literal["full", "partial"]
    lines: list[CreditNoteLineIn] | None = None


class InvoiceLineOut(DocumentLineOut):
    order_line_id: uuid.UUID | None
    delivery_line_id: uuid.UUID | None
    rectified_line_id: uuid.UUID | None


class SeriesRef(ApiModel):
    id: uuid.UUID
    code: str


class InstallmentOut(ApiModel):
    due_date: Date
    amount: DecimalStr
    amount_paid: DecimalStr


class InvoiceOut(CommercialDocOut):
    type: Literal["invoice", "credit_note"]
    series: SeriesRef | None
    fiscal_year_code: str | None
    rectified_invoice: RelatedDocRef | None
    credit_reason: str | None
    confirmed_at: datetime | None
    due_date: Date | None
    installments: list[InstallmentOut]
    amount_paid: DecimalStr
    amount_credited: DecimalStr
    amount_residual: DecimalStr
    payment_status: Literal["pending", "partial", "paid", "overdue"]
    salesperson: UserRef | None
    lines: list[InvoiceLineOut]


class InvoiceListItem(DocListItem):
    type: Literal["invoice", "credit_note"]
    due_date: Date | None
    payment_status: Literal["pending", "partial", "paid", "overdue"]
    amount_residual: DecimalStr
    salesperson: UserRef | None


class InvoicePayment(ApiModel):
    payment: RelatedDocRef
    amount: DecimalStr
    date: Date
