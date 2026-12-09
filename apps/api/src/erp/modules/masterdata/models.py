"""Modelos de maestros (docs/06-modelo-datos.md §4, db/schema.sql). Solo uso interno del modulo."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    FetchedValue,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from erp.shared.db import Auditable, Base, IdMixin, StampMixin, TenantMixin, VersionedMixin


class UomCategory(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "uom_categories"
    __entity_type__ = "uom_category"
    name: Mapped[str] = mapped_column(Text)
    uoms: Mapped[list["Uom"]] = relationship(back_populates="category", order_by="Uom.ratio, Uom.code")


class Uom(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "uoms"
    __entity_type__ = "uom"
    category_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("uom_categories.id"))
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    ratio: Mapped[Decimal] = mapped_column(Numeric(19, 6))
    rounding: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=Decimal("0.01"))
    is_reference: Mapped[bool] = mapped_column(Boolean, default=False)

    category: Mapped[UomCategory] = relationship(back_populates="uoms")


class Tax(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "taxes"
    __entity_type__ = "tax"
    name: Mapped[str] = mapped_column(Text)
    rate: Mapped[Decimal] = mapped_column(Numeric(9, 4))
    scope: Mapped[str] = mapped_column(Text)
    ledger_account_code: Mapped[str | None] = mapped_column(Text)
    valid_from: Mapped[date] = mapped_column(Date, default=date(2000, 1, 1))
    valid_to: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CompanyCurrency(TenantMixin, Base):
    __tablename__ = "company_currencies"
    currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id"), primary_key=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class ExchangeRate(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "exchange_rates"
    __entity_type__ = "exchange_rate"
    currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"))
    rate_date: Mapped[date] = mapped_column(Date)
    rate: Mapped[Decimal] = mapped_column(Numeric(19, 6))


class PaymentTerm(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "payment_terms"
    __entity_type__ = "payment_term"
    name: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    lines: Mapped[list["PaymentTermLine"]] = relationship(
        back_populates="term", cascade="all, delete-orphan", order_by="PaymentTermLine.seq"
    )


class PaymentTermLine(IdMixin, TenantMixin, Auditable, Base):
    __tablename__ = "payment_term_lines"
    __entity_type__ = "payment_term_line"
    __audit_parent__ = ("term", "payment_term")
    payment_term_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("payment_terms.id"))
    seq: Mapped[int] = mapped_column(SmallInteger)
    percentage: Mapped[Decimal] = mapped_column(Numeric(9, 4))
    days: Mapped[int] = mapped_column(Integer, default=0)
    end_of_month: Mapped[bool] = mapped_column(Boolean, default=False)
    term: Mapped[PaymentTerm] = relationship(back_populates="lines")


class PaymentMethod(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "payment_methods"
    __entity_type__ = "payment_method"
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Partner(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "partners"
    __entity_type__ = "partner"
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    trade_name: Mapped[str | None] = mapped_column(Text)
    tax_id: Mapped[str | None] = mapped_column(Text)
    # Mantenidos por trigger (R-14): FetchedValue evita que SQLAlchemy los sobrescriba.
    tax_id_norm: Mapped[str | None] = mapped_column(Text, server_default=FetchedValue(), server_onupdate=FetchedValue())
    enforce_tax_id_unique: Mapped[bool] = mapped_column(
        Boolean, server_default=FetchedValue(), server_onupdate=FetchedValue()
    )
    is_customer: Mapped[bool] = mapped_column(Boolean, default=False)
    is_supplier: Mapped[bool] = mapped_column(Boolean, default=False)
    email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    currency_code: Mapped[str | None] = mapped_column(String(3), ForeignKey("currencies.code"))
    customer_payment_term_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    customer_payment_method_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    supplier_payment_term_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    supplier_payment_method_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    credit_limit: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    salesperson_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    addresses: Mapped[list["PartnerAddress"]] = relationship(
        back_populates="partner",
        cascade="all, delete-orphan",
        order_by="PartnerAddress.type, PartnerAddress.created_at",
    )
    contacts: Mapped[list["PartnerContact"]] = relationship(
        back_populates="partner", cascade="all, delete-orphan", order_by="PartnerContact.created_at"
    )
    bank_accounts: Mapped[list["PartnerBankAccount"]] = relationship(
        back_populates="partner", cascade="all, delete-orphan", order_by="PartnerBankAccount.created_at"
    )


class PartnerAddress(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "partner_addresses"
    __entity_type__ = "partner_address"
    __audit_parent__ = ("partner", "partner")
    partner_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("partners.id"))
    type: Mapped[str] = mapped_column(Text)
    label: Mapped[str | None] = mapped_column(Text)
    street: Mapped[str] = mapped_column(Text)
    street2: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    postal_code: Mapped[str | None] = mapped_column(Text)
    province: Mapped[str | None] = mapped_column(Text)
    country_code: Mapped[str] = mapped_column(String(2))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    partner: Mapped[Partner] = relationship(back_populates="addresses")


class PartnerContact(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "partner_contacts"
    __entity_type__ = "partner_contact"
    __audit_parent__ = ("partner", "partner")
    partner_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("partners.id"))
    name: Mapped[str] = mapped_column(Text)
    role: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    partner: Mapped[Partner] = relationship(back_populates="contacts")


class PartnerBankAccount(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "partner_bank_accounts"
    __entity_type__ = "partner_bank_account"
    __audit_parent__ = ("partner", "partner")
    __audit_masked__ = frozenset({"iban"})
    partner_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("partners.id"))
    iban: Mapped[str] = mapped_column(Text)
    bic: Mapped[str | None] = mapped_column(Text)
    holder: Mapped[str | None] = mapped_column(Text)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    partner: Mapped[Partner] = relationship(back_populates="bank_accounts")


class ProductCategory(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "product_categories"
    __entity_type__ = "product_category"
    parent_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("product_categories.id"))
    name: Mapped[str] = mapped_column(Text)
    path: Mapped[str] = mapped_column(Text)
    depth: Mapped[int] = mapped_column(SmallInteger, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Product(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "products"
    __entity_type__ = "product"
    sku: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    type: Mapped[str] = mapped_column(Text)
    category_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("product_categories.id"))
    uom_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("uoms.id"))
    purchase_uom_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("uoms.id"))
    sale_price: Mapped[Decimal] = mapped_column(Numeric(19, 6), default=Decimal(0))
    standard_cost: Mapped[Decimal] = mapped_column(Numeric(19, 6), default=Decimal(0))
    barcode: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    tax_links: Mapped[list["ProductTax"]] = relationship(back_populates="product", cascade="all, delete-orphan")

    def tax_ids(self, scope: str) -> list[uuid.UUID]:
        return sorted((link.tax_id for link in self.tax_links if link.scope == scope), key=str)


class ProductTax(TenantMixin, Base):
    __tablename__ = "product_taxes"
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("products.id"), primary_key=True)
    tax_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("taxes.id"), primary_key=True)
    scope: Mapped[str] = mapped_column(Text)
    product: Mapped[Product] = relationship(back_populates="tax_links")
