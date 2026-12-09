"""Tipos y esquemas comunes (contrato 03-api.md §0.1 y arquitectura 6.2)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer, WithJsonSchema


def _reject_number(v: Any) -> Any:
    # Los importes, cantidades y tasas viajan como string decimal; un number JSON se rechaza.
    if isinstance(v, bool | int | float):
        raise ValueError("DECIMAL_MUST_BE_STRING")
    return v


def _fmt_decimal(d: Decimal) -> str:
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0")
        whole, _, frac = s.partition(".")
        s = f"{whole}.{frac.ljust(2, '0')}"
    else:
        s = f"{s}.00"
    return s


fmt_decimal = _fmt_decimal  # formato de salida de los decimales (tambien en params de errores)

DecimalStr = Annotated[
    Decimal,
    BeforeValidator(_reject_number),
    PlainSerializer(_fmt_decimal, return_type=str, when_used="json"),
    WithJsonSchema({"type": "string", "pattern": r"^-?\d+(\.\d+)?$", "examples": ["12.50"]}),
]

Name = Annotated[str, Field(min_length=1, max_length=200)]
ShortText = Annotated[str, Field(max_length=200)]
LongText = Annotated[str, Field(max_length=4000)]
CountryCode = Annotated[str, Field(pattern=r"^[A-Z]{2}$", examples=["ES"])]
CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$", examples=["EUR"])]


class ApiModel(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)


class StrictIn(ApiModel):
    """Entrada: rechaza campos desconocidos (los typos no se ignoran en silencio)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, from_attributes=True)


class VersionIn(StrictIn):
    version: int = Field(ge=1)


class UserRef(ApiModel):
    id: uuid.UUID
    name: str


class AddressIn(StrictIn):
    street: Name
    street2: ShortText | None = None
    city: Name
    postal_code: Annotated[str, Field(max_length=20)] | None = None
    province: ShortText | None = None
    country_code: CountryCode


class AddressOut(ApiModel):
    street: str | None = None
    street2: str | None = None
    city: str | None = None
    postal_code: str | None = None
    province: str | None = None
    country_code: str | None = None


class AuditStamp(ApiModel):
    created_at: datetime
    created_by: UserRef | None = None
    updated_at: datetime
    updated_by: UserRef | None = None
