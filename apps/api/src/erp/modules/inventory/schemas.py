"""Esquemas de inventario. Contrato: docs/03-api.md §3."""

import uuid
from datetime import date as Date
from datetime import datetime
from typing import Annotated

from pydantic import Field, field_validator

from erp.shared.commercial import ProductRef, RelatedDocRef, WarehouseRef
from erp.shared.schemas import (
    AddressIn,
    AddressOut,
    ApiModel,
    AuditStamp,
    DecimalStr,
    LongText,
    Name,
    ShortText,
    StrictIn,
    UserRef,
    VersionIn,
)


class WarehouseCreate(StrictIn):
    code: Annotated[str, Field(min_length=1, max_length=20)]
    name: Name
    address: AddressIn | None = None
    allow_negative_stock: bool = False


class WarehousePatch(VersionIn):
    code: Annotated[str, Field(min_length=1, max_length=20)] | None = None
    name: Name | None = None
    address: AddressIn | None = None
    allow_negative_stock: bool | None = None


class WarehouseOut(ApiModel):
    id: uuid.UUID
    code: str
    name: str
    address: AddressOut | None
    allow_negative_stock: bool
    is_active: bool
    version: int


# ------------------------------------------------------------------------------ stock y movimientos
class StockRow(ApiModel):
    product: ProductRef
    warehouse: WarehouseRef
    on_hand: DecimalStr
    reserved: DecimalStr
    available: DecimalStr
    incoming: DecimalStr
    avg_cost: DecimalStr | None = None  # solo con masterdata.product.view_cost
    value: DecimalStr | None = None


class StockMoveOut(ApiModel):
    id: uuid.UUID
    date: Date
    move_type: str
    product: ProductRef
    warehouse: WarehouseRef
    quantity: DecimalStr  # siempre positiva; el signo lo da move_type (direction)
    direction: int
    unit_cost: DecimalStr | None = None  # solo con view_cost
    total_value: DecimalStr | None = None
    source: RelatedDocRef
    user: UserRef | None
    created_at: datetime


class KardexOpening(ApiModel):
    quantity: DecimalStr
    value: DecimalStr | None = None


class KardexRow(ApiModel):
    move: StockMoveOut
    qty_in: DecimalStr
    qty_out: DecimalStr
    balance_qty: DecimalStr
    avg_cost_after: DecimalStr | None = None
    balance_value: DecimalStr | None = None


class KardexOut(ApiModel):
    product: ProductRef
    warehouse: WarehouseRef | None
    opening: KardexOpening
    rows: list[KardexRow]
    total: int
    page: int
    page_size: int


class StockMismatch(ApiModel):
    product_id: uuid.UUID
    warehouse_id: uuid.UUID
    level_qty: DecimalStr
    moves_qty: DecimalStr


class IntegrityOut(ApiModel):
    ok: bool
    mismatches: list[StockMismatch]


# ------------------------------------------------------------------------------ ajustes
Delta = Annotated[DecimalStr, Field(max_digits=18, decimal_places=6)]
Cost = Annotated[DecimalStr, Field(ge=0, max_digits=19, decimal_places=6)]
Reason = Annotated[str, Field(min_length=3, max_length=500)]


class AdjustmentLineIn(StrictIn):
    id: uuid.UUID | None = None
    product_id: uuid.UUID
    quantity_delta: Delta
    unit_cost: Cost | None = None
    note: ShortText | None = None

    @field_validator("quantity_delta")
    @classmethod
    def _nonzero(cls, v: object) -> object:
        if v == 0:
            raise ValueError("MUST_BE_NONZERO")
        return v


class AdjustmentIn(StrictIn):
    warehouse_id: uuid.UUID
    date: Date | None = None
    reason: Reason
    notes: LongText | None = None
    lines: Annotated[list[AdjustmentLineIn], Field(max_length=500)] = []


class AdjustmentPatch(VersionIn):
    warehouse_id: uuid.UUID | None = None
    date: Date | None = None
    reason: Reason | None = None
    notes: LongText | None = None
    lines: Annotated[list[AdjustmentLineIn], Field(max_length=500)] | None = None


class AdjustmentLineOut(ApiModel):
    id: uuid.UUID
    line_no: int
    product: ProductRef
    quantity_delta: DecimalStr
    unit_cost: DecimalStr | None
    note: str | None


class AdjustmentOut(AuditStamp):
    id: uuid.UUID
    number: str
    status: str
    warehouse: WarehouseRef
    date: Date
    reason: str
    notes: str | None
    confirmed_at: datetime | None
    confirmed_by: UserRef | None
    lines: list[AdjustmentLineOut]
    related: list[RelatedDocRef]
    version: int


class AdjustmentListItem(ApiModel):
    id: uuid.UUID
    number: str
    status: str
    date: Date
    warehouse: WarehouseRef
    reason: str
    lines_count: int
    version: int
