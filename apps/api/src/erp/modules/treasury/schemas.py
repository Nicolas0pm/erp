"""Esquemas de tesoreria minima (docs/03-api.md §6)."""

import uuid
from datetime import date
from datetime import date as Date
from typing import Annotated, Literal

from pydantic import Field

from erp.shared.commercial import PartnerRef, RelatedDocRef
from erp.shared.schemas import ApiModel, AuditStamp, CurrencyCode, DecimalStr, LongText, ShortText, StrictIn, VersionIn

Money = Annotated[DecimalStr, Field(gt=0, max_digits=19, decimal_places=4)]


class AllocationIn(StrictIn):
    document_type: Literal["sales_invoice", "supplier_invoice"]
    document_id: uuid.UUID
    amount: Money


class PaymentIn(StrictIn):
    direction: Literal["inbound", "outbound"]
    partner_id: uuid.UUID
    date: Date | None = None
    amount: Money
    currency_code: CurrencyCode | None = None
    payment_method_id: uuid.UUID
    reference: ShortText | None = None
    notes: LongText | None = None
    allocations: Annotated[list[AllocationIn], Field(max_length=100)]


class PaymentCancelIn(VersionIn):
    reason: Annotated[str, Field(min_length=3, max_length=500)]


class MethodRef(ApiModel):
    id: uuid.UUID
    name: str


class AllocationOut(ApiModel):
    document: RelatedDocRef
    amount: DecimalStr


class PaymentOut(AuditStamp):
    id: uuid.UUID
    number: str
    direction: str
    status: str
    date: Date
    partner: PartnerRef
    amount: DecimalStr
    currency_code: str
    payment_method: MethodRef
    reference: str | None
    notes: str | None
    allocations: list[AllocationOut]
    cancel_reason: str | None
    related: list[RelatedDocRef]
    version: int


class PaymentListItem(ApiModel):
    id: uuid.UUID
    number: str
    direction: str
    status: str
    date: Date
    partner: PartnerRef
    amount: DecimalStr
    currency_code: str
    payment_method: MethodRef
    reference: str | None
    version: int


class OpenItem(ApiModel):
    document: RelatedDocRef
    due_date: date
    total: DecimalStr
    residual: DecimalStr
