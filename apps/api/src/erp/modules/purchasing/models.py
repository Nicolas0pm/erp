"""Modelos de compras (docs/06-modelo-datos.md §3.6-3.8, db/schema.sql). Solo uso interno del modulo."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from erp.shared.db import Auditable, Base, IdMixin, StampMixin, TenantMixin, VersionedMixin


def _fk(target: str) -> Mapped[uuid.UUID]:
    return mapped_column(Uuid(as_uuid=True), ForeignKey(target))


def _opt_fk(target: str) -> Mapped[uuid.UUID | None]:
    return mapped_column(Uuid(as_uuid=True), ForeignKey(target), nullable=True)


class _DocBase(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable):
    """Cabecera de documento comercial (versionada, auditada)."""


class _DocHeader(_DocBase):
    """Documento numerado al crear."""

    series_id: Mapped[uuid.UUID] = _fk("document_series.id")
    fiscal_year_id: Mapped[uuid.UUID] = _fk("fiscal_years.id")
    number_seq: Mapped[int] = mapped_column(BigInteger)
    number: Mapped[str] = mapped_column(Text)


class _CommercialFields:
    currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"))
    exchange_rate: Mapped[Decimal] = mapped_column(Numeric(19, 6), default=Decimal(1))
    prices_include_tax: Mapped[bool] = mapped_column(Boolean)
    payment_term_id: Mapped[uuid.UUID | None] = _opt_fk("payment_terms.id")
    payment_method_id: Mapped[uuid.UUID | None] = _opt_fk("payment_methods.id")
    billing_address_id: Mapped[uuid.UUID | None] = _opt_fk("partner_addresses.id")
    delivery_address_id: Mapped[uuid.UUID | None] = _opt_fk("partner_addresses.id")
    notes: Mapped[str | None] = mapped_column(Text)
    internal_notes: Mapped[str | None] = mapped_column(Text)
    partner_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    amount_net: Mapped[Decimal] = mapped_column(Numeric(19, 4), default=Decimal(0))
    amount_tax: Mapped[Decimal] = mapped_column(Numeric(19, 4), default=Decimal(0))
    amount_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), default=Decimal(0))


# ------------------------------------------------------------------------------ ordenes de compra
class PurchaseOrder(_DocHeader, _CommercialFields, Base):
    __tablename__ = "purchase_orders"
    __entity_type__ = "purchase_order"
    partner_id: Mapped[uuid.UUID] = _fk("partners.id")
    order_date: Mapped[date] = mapped_column(Date)
    warehouse_id: Mapped[uuid.UUID] = _fk("warehouses.id")
    expected_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, default="draft")
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    close_reason: Mapped[str | None] = mapped_column(Text)

    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="PurchaseOrderLine.line_no"
    )


class PurchaseOrderLine(IdMixin, TenantMixin, Auditable, Base):
    __tablename__ = "purchase_order_lines"
    __entity_type__ = "purchase_order_line"
    __audit_parent__ = ("order", "purchase_order")
    __audit_ignored__ = frozenset({"qty_received", "qty_invoiced"})
    order_id: Mapped[uuid.UUID] = _fk("purchase_orders.id")
    line_no: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[uuid.UUID | None] = _opt_fk("products.id")
    description: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    uom_id: Mapped[uuid.UUID] = _fk("uoms.id")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(19, 6))
    discount_pct: Mapped[Decimal] = mapped_column(Numeric(9, 4), default=Decimal(0))
    line_net: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    qty_received: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=Decimal(0))
    qty_invoiced: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=Decimal(0))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    order: Mapped[PurchaseOrder] = relationship(back_populates="lines")
    taxes: Mapped[list["PurchaseOrderLineTax"]] = relationship(cascade="all, delete-orphan")


class PurchaseOrderLineTax(TenantMixin, Base):
    __tablename__ = "purchase_order_line_taxes"
    line_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("purchase_order_lines.id"), primary_key=True
    )
    tax_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("taxes.id"), primary_key=True)
    tax_scope: Mapped[str] = mapped_column(Text, default="purchase")
    tax_name: Mapped[str] = mapped_column(Text)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(9, 4))


# ------------------------------------------------------------------------------ recepciones
class PurchaseReceipt(_DocHeader, Base):
    __tablename__ = "purchase_receipts"
    __entity_type__ = "purchase_receipt"
    order_id: Mapped[uuid.UUID] = _fk("purchase_orders.id")
    partner_id: Mapped[uuid.UUID] = _fk("partners.id")
    warehouse_id: Mapped[uuid.UUID] = _fk("warehouses.id")
    receipt_date: Mapped[date] = mapped_column(Date)
    supplier_delivery_note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="draft")
    notes: Mapped[str | None] = mapped_column(Text)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    validated_by: Mapped[uuid.UUID | None] = _opt_fk("users.id")

    lines: Mapped[list["PurchaseReceiptLine"]] = relationship(
        back_populates="receipt", cascade="all, delete-orphan", order_by="PurchaseReceiptLine.line_no"
    )


class PurchaseReceiptLine(IdMixin, TenantMixin, Auditable, Base):
    __tablename__ = "purchase_receipt_lines"
    __entity_type__ = "purchase_receipt_line"
    __audit_parent__ = ("receipt", "purchase_receipt")
    receipt_id: Mapped[uuid.UUID] = _fk("purchase_receipts.id")
    line_no: Mapped[int] = mapped_column(Integer)
    order_line_id: Mapped[uuid.UUID] = _fk("purchase_order_lines.id")
    product_id: Mapped[uuid.UUID] = _fk("products.id")
    uom_id: Mapped[uuid.UUID] = _fk("uoms.id")
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    quantity_base: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(19, 6))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    receipt: Mapped[PurchaseReceipt] = relationship(back_populates="lines")


# ------------------------------------------------------------------------------ facturas de proveedor
class SupplierInvoice(_DocBase, _CommercialFields, Base):
    """Numerada al CONFIRMAR (03 §5.3): serie, ejercicio y numero son NULL en borrador."""

    __tablename__ = "supplier_invoices"
    __entity_type__ = "supplier_invoice"
    series_id: Mapped[uuid.UUID | None] = _opt_fk("document_series.id")
    fiscal_year_id: Mapped[uuid.UUID | None] = _opt_fk("fiscal_years.id")
    number_seq: Mapped[int | None] = mapped_column(BigInteger)
    number: Mapped[str | None] = mapped_column(Text)
    supplier_invoice_number: Mapped[str] = mapped_column(Text)
    partner_id: Mapped[uuid.UUID] = _fk("partners.id")
    invoice_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, default="draft")
    payment_status: Mapped[str] = mapped_column(Text, default="pending")
    amount_residual: Mapped[Decimal] = mapped_column(Numeric(19, 4), default=Decimal(0))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[uuid.UUID | None] = _opt_fk("users.id")
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = _opt_fk("users.id")
    cancel_reason: Mapped[str | None] = mapped_column(Text)

    lines: Mapped[list["SupplierInvoiceLine"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="SupplierInvoiceLine.line_no"
    )
    taxes: Mapped[list["SupplierInvoiceTax"]] = relationship(cascade="all, delete-orphan")
    installments: Mapped[list["SupplierInvoiceInstallment"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="SupplierInvoiceInstallment.seq"
    )


class SupplierInvoiceLine(IdMixin, TenantMixin, Auditable, Base):
    __tablename__ = "supplier_invoice_lines"
    __entity_type__ = "supplier_invoice_line"
    __audit_parent__ = ("invoice", "supplier_invoice")
    invoice_id: Mapped[uuid.UUID] = _fk("supplier_invoices.id")
    order_line_id: Mapped[uuid.UUID | None] = _opt_fk("purchase_order_lines.id")
    receipt_line_id: Mapped[uuid.UUID | None] = _opt_fk("purchase_receipt_lines.id")
    line_no: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[uuid.UUID | None] = _opt_fk("products.id")
    description: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    uom_id: Mapped[uuid.UUID] = _fk("uoms.id")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(19, 6))
    discount_pct: Mapped[Decimal] = mapped_column(Numeric(9, 4), default=Decimal(0))
    line_net: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    invoice: Mapped[SupplierInvoice] = relationship(back_populates="lines")
    taxes: Mapped[list["SupplierInvoiceLineTax"]] = relationship(cascade="all, delete-orphan")


class SupplierInvoiceLineTax(TenantMixin, Base):
    __tablename__ = "supplier_invoice_line_taxes"
    invoice_id: Mapped[uuid.UUID] = _fk("supplier_invoices.id")
    line_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("supplier_invoice_lines.id"), primary_key=True
    )
    tax_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("taxes.id"), primary_key=True)
    tax_scope: Mapped[str] = mapped_column(Text, default="purchase")
    tax_name: Mapped[str] = mapped_column(Text)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(9, 4))


class SupplierInvoiceTax(TenantMixin, Base):
    __tablename__ = "supplier_invoice_taxes"
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("supplier_invoices.id"), primary_key=True
    )
    tax_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("taxes.id"), primary_key=True)
    tax_scope: Mapped[str] = mapped_column(Text, default="purchase")
    tax_name: Mapped[str] = mapped_column(Text)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(9, 4))
    base_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))


class SupplierInvoiceInstallment(IdMixin, TenantMixin, Base):
    __tablename__ = "supplier_invoice_installments"
    invoice_id: Mapped[uuid.UUID] = _fk("supplier_invoices.id")
    seq: Mapped[int] = mapped_column(SmallInteger)
    due_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    amount_residual: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    invoice: Mapped[SupplierInvoice] = relationship(back_populates="installments")
