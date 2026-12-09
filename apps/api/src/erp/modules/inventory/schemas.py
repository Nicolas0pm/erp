"""Esquemas de inventario (en esta fase solo almacenes). Contrato: docs/03-api.md §3."""

import uuid
from typing import Annotated

from pydantic import Field

from erp.shared.schemas import AddressIn, AddressOut, ApiModel, Name, StrictIn, VersionIn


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
