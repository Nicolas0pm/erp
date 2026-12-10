"""Esquemas de maestros. Contrato: docs/03-api.md §2 y §3 (almacenes)."""

import re
import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from erp.shared.schemas import (
    AddressIn,
    ApiModel,
    AuditStamp,
    CurrencyCode,
    DecimalStr,
    LongText,
    Name,
    ShortText,
    StrictIn,
    VersionIn,
)

Code = Annotated[str, Field(min_length=1, max_length=40)]
OptEmail = Annotated[str, Field(max_length=254)]


def _check_iban(v: str) -> str:
    iban = re.sub(r"\s+", "", v).upper()
    if not re.fullmatch(r"[A-Z]{2}[0-9]{2}[0-9A-Z]{9,30}", iban):
        raise ValueError("INVALID_IBAN")
    rearranged = iban[4:] + iban[:4]
    digits = "".join(str(int(ch, 36)) for ch in rearranged)
    if int(digits) % 97 != 1:
        raise ValueError("INVALID_IBAN")
    return iban


# ---------------------------------------------------------------- terceros
class PartnerAddressIn(AddressIn):
    id: uuid.UUID | None = None
    type: Literal["billing", "delivery"]
    label: ShortText | None = None
    is_default: bool = False


class PartnerAddressOut(ApiModel):
    id: uuid.UUID
    type: str
    label: str | None
    is_default: bool
    street: str
    street2: str | None
    city: str
    postal_code: str | None
    province: str | None
    country_code: str


class PartnerContactIn(StrictIn):
    id: uuid.UUID | None = None
    name: Name
    role: ShortText | None = None
    email: OptEmail | None = None
    phone: Annotated[str, Field(max_length=40)] | None = None
    is_primary: bool = False


class PartnerContactOut(ApiModel):
    id: uuid.UUID
    name: str
    role: str | None
    email: str | None
    phone: str | None
    is_primary: bool


class BankAccountIn(StrictIn):
    id: uuid.UUID | None = None
    iban: str
    bic: Annotated[str, Field(max_length=11)] | None = None
    holder: ShortText | None = None
    is_default: bool = False

    @field_validator("iban")
    @classmethod
    def _iban(cls, v: str) -> str:
        return _check_iban(v)


class BankAccountOut(ApiModel):
    id: uuid.UUID
    iban: str
    bic: str | None
    holder: str | None
    is_default: bool


class PartnerFields(StrictIn):
    code: Code | None = None
    name: Name
    trade_name: ShortText | None = None
    tax_id: Annotated[str, Field(max_length=40)] | None = None
    email: OptEmail | None = None
    phone: Annotated[str, Field(max_length=40)] | None = None
    website: Annotated[str, Field(max_length=200, pattern=r"^https?://\S+$")] | None = None
    currency_code: CurrencyCode | None = None
    customer_payment_term_id: uuid.UUID | None = None
    customer_payment_method_id: uuid.UUID | None = None
    credit_limit: DecimalStr | None = Field(default=None, ge=0)
    salesperson_id: uuid.UUID | None = None
    supplier_payment_term_id: uuid.UUID | None = None
    supplier_payment_method_id: uuid.UUID | None = None
    addresses: list[PartnerAddressIn] = []
    contacts: list[PartnerContactIn] = []
    bank_accounts: list[BankAccountIn] = []
    notes: LongText | None = None

    @model_validator(mode="after")
    def _addresses(self) -> "PartnerFields":
        if self.addresses:
            billing_defaults = [a for a in self.addresses if a.type == "billing" and a.is_default]
            if len(billing_defaults) != 1:
                raise ValueError("EXACTLY_ONE_DEFAULT_BILLING_ADDRESS")
            for t in ("billing", "delivery"):
                if sum(1 for a in self.addresses if a.type == t and a.is_default) > 1:
                    raise ValueError("MULTIPLE_DEFAULT_ADDRESSES")
        if sum(1 for c in self.contacts if c.is_primary) > 1:
            raise ValueError("MULTIPLE_PRIMARY_CONTACTS")
        if sum(1 for b in self.bank_accounts if b.is_default) > 1:
            raise ValueError("MULTIPLE_DEFAULT_BANK_ACCOUNTS")
        return self


class PartnerIn(PartnerFields):
    pass


class PartnerPatch(StrictIn):
    """PartnerIn parcial + version. Si se envia una coleccion, es el conjunto final (reemplazo)."""

    version: int = Field(ge=1)
    code: Code | None = None
    name: Name | None = None
    trade_name: ShortText | None = None
    tax_id: Annotated[str, Field(max_length=40)] | None = None
    email: OptEmail | None = None
    phone: Annotated[str, Field(max_length=40)] | None = None
    website: Annotated[str, Field(max_length=200, pattern=r"^https?://\S+$")] | None = None
    currency_code: CurrencyCode | None = None
    customer_payment_term_id: uuid.UUID | None = None
    customer_payment_method_id: uuid.UUID | None = None
    credit_limit: DecimalStr | None = Field(default=None, ge=0)
    salesperson_id: uuid.UUID | None = None
    supplier_payment_term_id: uuid.UUID | None = None
    supplier_payment_method_id: uuid.UUID | None = None
    addresses: list[PartnerAddressIn] | None = None
    contacts: list[PartnerContactIn] | None = None
    bank_accounts: list[BankAccountIn] | None = None
    notes: LongText | None = None

    @model_validator(mode="after")
    def _collections(self) -> "PartnerPatch":
        if self.addresses:
            if sum(1 for a in self.addresses if a.type == "billing" and a.is_default) != 1:
                raise ValueError("EXACTLY_ONE_DEFAULT_BILLING_ADDRESS")
            for t in ("billing", "delivery"):
                if sum(1 for a in self.addresses if a.type == t and a.is_default) > 1:
                    raise ValueError("MULTIPLE_DEFAULT_ADDRESSES")
        if self.contacts and sum(1 for c in self.contacts if c.is_primary) > 1:
            raise ValueError("MULTIPLE_PRIMARY_CONTACTS")
        if self.bank_accounts and sum(1 for b in self.bank_accounts if b.is_default) > 1:
            raise ValueError("MULTIPLE_DEFAULT_BANK_ACCOUNTS")
        return self


class TaxIdMatch(ApiModel):
    id: uuid.UUID
    code: str
    name: str
    is_customer: bool
    is_supplier: bool


class PartnerWarning(ApiModel):
    code: Literal["DUPLICATE_TAX_ID"]
    matches: list[TaxIdMatch]


class PartnerOut(AuditStamp):
    id: uuid.UUID
    code: str
    name: str
    trade_name: str | None
    tax_id: str | None
    email: str | None
    phone: str | None
    website: str | None
    currency_code: str | None
    customer_payment_term_id: uuid.UUID | None
    customer_payment_method_id: uuid.UUID | None
    credit_limit: DecimalStr | None
    salesperson_id: uuid.UUID | None
    supplier_payment_term_id: uuid.UUID | None
    supplier_payment_method_id: uuid.UUID | None
    addresses: list[PartnerAddressOut]
    contacts: list[PartnerContactOut]
    bank_accounts: list[BankAccountOut]
    notes: str | None
    is_customer: bool
    is_supplier: bool
    is_active: bool
    version: int
    warnings: list[PartnerWarning] | None = None


class PartnerListItem(ApiModel):
    id: uuid.UUID
    code: str
    name: str
    tax_id: str | None
    city: str | None
    email: str | None
    phone: str | None
    is_active: bool


class TaxIdCheckOut(ApiModel):
    matches: list[TaxIdMatch]


# ---------------------------------------------------------------- productos
ProductType = Literal["storable", "consumable", "service"]


class ProductFields(StrictIn):
    sku: Annotated[str, Field(min_length=1, max_length=60)]
    name: Name
    description: LongText | None = None
    type: ProductType
    category_id: uuid.UUID | None = None
    uom_id: uuid.UUID
    purchase_uom_id: uuid.UUID | None = None
    sale_price: DecimalStr = Field(ge=0)
    standard_cost: DecimalStr = Field(default=Decimal(0), ge=0)
    barcode: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    sale_tax_ids: list[uuid.UUID] = []
    purchase_tax_ids: list[uuid.UUID] = []
    notes: LongText | None = None


class ProductIn(ProductFields):
    pass


class ProductPatch(StrictIn):
    version: int = Field(ge=1)
    sku: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    name: Name | None = None
    description: LongText | None = None
    type: ProductType | None = None
    category_id: uuid.UUID | None = None
    uom_id: uuid.UUID | None = None
    purchase_uom_id: uuid.UUID | None = None
    sale_price: DecimalStr | None = Field(default=None, ge=0)
    standard_cost: DecimalStr | None = Field(default=None, ge=0)
    barcode: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    sale_tax_ids: list[uuid.UUID] | None = None
    purchase_tax_ids: list[uuid.UUID] | None = None
    notes: LongText | None = None


class StockSummary(ApiModel):
    on_hand: DecimalStr
    reserved: DecimalStr
    available: DecimalStr
    incoming: DecimalStr


class ProductOut(AuditStamp):
    id: uuid.UUID
    sku: str
    name: str
    description: str | None
    type: str
    category_id: uuid.UUID | None
    uom_id: uuid.UUID
    purchase_uom_id: uuid.UUID | None
    sale_price: DecimalStr
    standard_cost: DecimalStr | None
    barcode: str | None
    sale_tax_ids: list[uuid.UUID]
    purchase_tax_ids: list[uuid.UUID]
    notes: str | None
    is_active: bool
    image_url: str | None
    avg_cost: DecimalStr | None = None
    stock_summary: StockSummary | None = None
    version: int


class ProductListItem(ApiModel):
    id: uuid.UUID
    sku: str
    name: str
    type: str
    category_name: str | None
    uom_code: str
    sale_price: DecimalStr
    is_active: bool


class CategoryCreate(StrictIn):
    name: Name
    parent_id: uuid.UUID | None = None


class CategoryUpdate(VersionIn):
    name: Name | None = None
    parent_id: uuid.UUID | None = None


class CategoryOut(ApiModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    path: str
    depth: int
    is_active: bool
    version: int


# ---------------------------------------------------------------- unidades
class ReferenceUomIn(StrictIn):
    code: Annotated[str, Field(min_length=1, max_length=20)]
    name: Name
    rounding: DecimalStr = Field(default=Decimal("0.01"), gt=0)


class UomCategoryCreate(StrictIn):
    name: Name
    reference_uom: ReferenceUomIn


class UomCreate(StrictIn):
    category_id: uuid.UUID
    code: Annotated[str, Field(min_length=1, max_length=20)]
    name: Name
    ratio: DecimalStr = Field(gt=0)
    rounding: DecimalStr = Field(default=Decimal("0.01"), gt=0)


class UomUpdate(VersionIn):
    name: Name | None = None
    rounding: DecimalStr | None = Field(default=None, gt=0)
    ratio: DecimalStr | None = Field(default=None, gt=0)


class UomOut(ApiModel):
    id: uuid.UUID
    category_id: uuid.UUID
    code: str
    name: str
    ratio: DecimalStr
    rounding: DecimalStr
    is_reference: bool
    is_active: bool = True
    version: int


class UomCategoryOut(ApiModel):
    id: uuid.UUID
    name: str
    uoms: list[UomOut]


# ---------------------------------------------------------------- impuestos
TaxScope = Literal["sale", "purchase"]


class TaxIn(StrictIn):
    name: Name
    rate: DecimalStr = Field(ge=-100, le=100)
    scope: TaxScope
    ledger_account_code: Annotated[str, Field(max_length=20)] | None = None
    valid_from: date | None = None
    valid_to: date | None = None

    @model_validator(mode="after")
    def _dates(self) -> "TaxIn":
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("VALID_TO_BEFORE_FROM")
        return self


class TaxPatch(VersionIn):
    name: Name | None = None
    rate: DecimalStr | None = Field(default=None, ge=-100, le=100)
    ledger_account_code: Annotated[str, Field(max_length=20)] | None = None
    valid_from: date | None = None
    valid_to: date | None = None


class TaxOut(ApiModel):
    id: uuid.UUID
    name: str
    rate: DecimalStr
    scope: str
    ledger_account_code: str | None
    valid_from: date
    valid_to: date | None
    is_active: bool
    version: int


# ---------------------------------------------------------------- monedas
class CurrencyOut(ApiModel):
    code: str
    name: str
    symbol: str
    decimals: int
    enabled: bool
    is_base: bool


class CurrencyEnabledIn(StrictIn):
    enabled: bool


class RateIn(StrictIn):
    date: date
    rate: DecimalStr = Field(gt=0)


class RateOut(ApiModel):
    id: uuid.UUID
    date: date
    rate: DecimalStr


class RateOnOut(ApiModel):
    date: date
    rate: DecimalStr


# ---------------------------------------------------------------- pagos
class PaymentTermLineIn(StrictIn):
    percent: DecimalStr = Field(gt=0, le=100)
    days: int = Field(ge=0, le=3650)
    end_of_month: bool = False


class PaymentTermLineOut(ApiModel):
    id: uuid.UUID
    percent: DecimalStr
    days: int
    end_of_month: bool


class PaymentTermCreate(StrictIn):
    name: Name
    lines: list[PaymentTermLineIn] = Field(min_length=1, max_length=12)


class PaymentTermPatch(VersionIn):
    name: Name | None = None
    is_active: bool | None = None
    lines: list[PaymentTermLineIn] | None = Field(default=None, min_length=1, max_length=12)


class PaymentTermOut(ApiModel):
    id: uuid.UUID
    name: str
    is_active: bool
    lines: list[PaymentTermLineOut]
    version: int


class InstallmentOut(ApiModel):
    due_date: date
    amount: DecimalStr


PaymentKind = Literal["cash", "transfer", "card", "promissory_note", "other"]


class PaymentMethodCreate(StrictIn):
    name: Name
    code: Annotated[str, Field(min_length=1, max_length=20)]
    kind: PaymentKind


class PaymentMethodPatch(VersionIn):
    name: Name | None = None
    code: Annotated[str, Field(min_length=1, max_length=20)] | None = None
    kind: PaymentKind | None = None
    is_active: bool | None = None


class PaymentMethodOut(ApiModel):
    id: uuid.UUID
    name: str
    code: str
    kind: str
    is_active: bool
    version: int
