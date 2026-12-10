"""Modelos de ventas (docs/06-modelo-datos.md, db/schema.sql). Solo uso interno del modulo."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, FetchedValue, ForeignKey, Integer, Numeric, SmallInteger, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from erp.shared.db import Auditable, Base, IdMixin, TenantMixin, VersionedMixin
from erp.shared.docmodels import CommercialFields, DocBase, DocHeader, fk, opt_fk


class _LineStamps:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )


class _LineFields:
    line_no: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[uuid.UUID | None] = opt_fk("products.id")
    description: Mapped[str] = mapped_column(Text)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    uom_id: Mapped[uuid.UUID] = fk("uoms.id")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(19, 6))
    discount_pct: Mapped[Decimal] = mapped_column(Numeric(9, 4), default=Decimal(0))
    line_net: Mapped[Decimal] = mapped_column(Numeric(19, 4))


# ------------------------------------------------------------------------------ presupuestos
class SalesQuote(DocHeader, CommercialFields, Base):
    __tablename__ = "sales_quotes"
    __entity_type__ = "sales_quote"
    partner_id: Mapped[uuid.UUID] = fk("partners.id")
    quote_date: Mapped[date] = mapped_column(Date)
    valid_until: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, default="draft")
    reject_reason: Mapped[str | None] = mapped_column(Text)
    salesperson_id: Mapped[uuid.UUID | None] = opt_fk("users.id")

    lines: Mapped[list["SalesQuoteLine"]] = relationship(
        back_populates="quote", cascade="all, delete-orphan", order_by="SalesQuoteLine.line_no"
    )


class SalesQuoteLine(_LineFields, IdMixin, TenantMixin, _LineStamps, Auditable, Base):
    __tablename__ = "sales_quote_lines"
    __entity_type__ = "sales_quote_line"
    __audit_parent__ = ("quote", "sales_quote")
    quote_id: Mapped[uuid.UUID] = fk("sales_quotes.id")
    quote: Mapped[SalesQuote] = relationship(back_populates="lines")
    taxes: Mapped[list["SalesQuoteLineTax"]] = relationship(cascade="all, delete-orphan")


class SalesQuoteLineTax(TenantMixin, Base):
    __tablename__ = "sales_quote_line_taxes"
    line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sales_quote_lines.id"), primary_key=True)
    tax_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("taxes.id"), primary_key=True)
    tax_scope: Mapped[str] = mapped_column(Text, default="sale")
    tax_name: Mapped[str] = mapped_column(Text)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(9, 4))


# ------------------------------------------------------------------------------ pedidos
class SalesOrder(DocHeader, CommercialFields, Base):
    __tablename__ = "sales_orders"
    __entity_type__ = "sales_order"
    partner_id: Mapped[uuid.UUID] = fk("partners.id")
    order_date: Mapped[date] = mapped_column(Date)
    quote_id: Mapped[uuid.UUID | None] = opt_fk("sales_quotes.id")
    warehouse_id: Mapped[uuid.UUID] = fk("warehouses.id")
    promised_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, default="draft")
    delivery_status: Mapped[str] = mapped_column(Text, default="pending")
    invoice_status: Mapped[str] = mapped_column(Text, default="pending")
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    salesperson_id: Mapped[uuid.UUID | None] = opt_fk("users.id")

    lines: Mapped[list["SalesOrderLine"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="SalesOrderLine.line_no"
    )


class SalesOrderLine(_LineFields, IdMixin, TenantMixin, _LineStamps, Auditable, Base):
    __tablename__ = "sales_order_lines"
    __entity_type__ = "sales_order_line"
    __audit_parent__ = ("order", "sales_order")
    __audit_ignored__ = frozenset({"qty_delivered", "qty_invoiced"})
    order_id: Mapped[uuid.UUID] = fk("sales_orders.id")
    quote_line_id: Mapped[uuid.UUID | None] = opt_fk("sales_quote_lines.id")
    qty_delivered: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=Decimal(0))
    qty_invoiced: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=Decimal(0))
    order: Mapped[SalesOrder] = relationship(back_populates="lines")
    taxes: Mapped[list["SalesOrderLineTax"]] = relationship(cascade="all, delete-orphan")


class SalesOrderLineTax(TenantMixin, Base):
    __tablename__ = "sales_order_line_taxes"
    line_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sales_order_lines.id"), primary_key=True)
    tax_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("taxes.id"), primary_key=True)
    tax_scope: Mapped[str] = mapped_column(Text, default="sale")
    tax_name: Mapped[str] = mapped_column(Text)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(9, 4))


class StockReservation(IdMixin, TenantMixin, _LineStamps, VersionedMixin, Base):
    __tablename__ = "stock_reservations"
    order_line_id: Mapped[uuid.UUID] = fk("sales_order_lines.id")
    product_id: Mapped[uuid.UUID] = fk("products.id")
    warehouse_id: Mapped[uuid.UUID] = fk("warehouses.id")
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))  # unidad base
    status: Mapped[str] = mapped_column(Text, default="active")


# ------------------------------------------------------------------------------ albaranes
class SalesDelivery(DocHeader, Base):
    __tablename__ = "sales_deliveries"
    __entity_type__ = "sales_delivery"
    order_id: Mapped[uuid.UUID] = fk("sales_orders.id")
    partner_id: Mapped[uuid.UUID] = fk("partners.id")
    warehouse_id: Mapped[uuid.UUID] = fk("warehouses.id")
    delivery_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, default="draft")
    delivery_address_id: Mapped[uuid.UUID | None] = opt_fk("partner_addresses.id")
    notes: Mapped[str | None] = mapped_column(Text)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    validated_by: Mapped[uuid.UUID | None] = opt_fk("users.id")

    lines: Mapped[list["SalesDeliveryLine"]] = relationship(
        back_populates="delivery", cascade="all, delete-orphan", order_by="SalesDeliveryLine.line_no"
    )


class SalesDeliveryLine(IdMixin, TenantMixin, _LineStamps, Auditable, Base):
    __tablename__ = "sales_delivery_lines"
    __entity_type__ = "sales_delivery_line"
    __audit_parent__ = ("delivery", "sales_delivery")
    delivery_id: Mapped[uuid.UUID] = fk("sales_deliveries.id")
    line_no: Mapped[int] = mapped_column(Integer)
    order_line_id: Mapped[uuid.UUID] = fk("sales_order_lines.id")
    product_id: Mapped[uuid.UUID] = fk("products.id")
    uom_id: Mapped[uuid.UUID] = fk("uoms.id")
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    quantity_base: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    delivery: Mapped[SalesDelivery] = relationship(back_populates="lines")


# ------------------------------------------------------------------------------ facturas
class SalesInvoice(DocBase, CommercialFields, Base):
    """Numerada al CONFIRMAR (serie, ejercicio y numero NULL en borrador). Solo borrador y confirmada."""

    __tablename__ = "sales_invoices"
    __entity_type__ = "sales_invoice"
    series_id: Mapped[uuid.UUID | None] = opt_fk("document_series.id")
    fiscal_year_id: Mapped[uuid.UUID | None] = opt_fk("fiscal_years.id")
    number_seq: Mapped[int | None] = mapped_column(Integer)
    number: Mapped[str | None] = mapped_column(Text)
    invoice_type: Mapped[str] = mapped_column(Text, default="invoice")
    partner_id: Mapped[uuid.UUID] = fk("partners.id")
    invoice_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(Text, default="draft")
    payment_status: Mapped[str] = mapped_column(Text, default="pending")
    amount_residual: Mapped[Decimal] = mapped_column(Numeric(19, 4), default=Decimal(0))
    rectified_invoice_id: Mapped[uuid.UUID | None] = opt_fk("sales_invoices.id")
    rectification_reason: Mapped[str | None] = mapped_column(Text)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[uuid.UUID | None] = opt_fk("users.id")
    salesperson_id: Mapped[uuid.UUID | None] = opt_fk("users.id")

    lines: Mapped[list["SalesInvoiceLine"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="SalesInvoiceLine.line_no"
    )
    taxes: Mapped[list["SalesInvoiceTax"]] = relationship(cascade="all, delete-orphan")
    installments: Mapped[list["SalesInvoiceInstallment"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="SalesInvoiceInstallment.seq"
    )


class SalesInvoiceLine(_LineFields, IdMixin, TenantMixin, _LineStamps, Auditable, Base):
    __tablename__ = "sales_invoice_lines"
    __entity_type__ = "sales_invoice_line"
    __audit_parent__ = ("invoice", "sales_invoice")
    invoice_id: Mapped[uuid.UUID] = fk("sales_invoices.id")
    order_line_id: Mapped[uuid.UUID | None] = opt_fk("sales_order_lines.id")
    delivery_line_id: Mapped[uuid.UUID | None] = opt_fk("sales_delivery_lines.id")
    rectified_line_id: Mapped[uuid.UUID | None] = opt_fk("sales_invoice_lines.id")
    invoice: Mapped[SalesInvoice] = relationship(back_populates="lines")
    taxes: Mapped[list["SalesInvoiceLineTax"]] = relationship(cascade="all, delete-orphan")


class SalesInvoiceLineTax(TenantMixin, Base):
    __tablename__ = "sales_invoice_line_taxes"
    invoice_id: Mapped[uuid.UUID] = fk("sales_invoices.id")
    line_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("sales_invoice_lines.id"), primary_key=True
    )
    tax_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("taxes.id"), primary_key=True)
    tax_scope: Mapped[str] = mapped_column(Text, default="sale")
    tax_name: Mapped[str] = mapped_column(Text)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(9, 4))


class SalesInvoiceTax(TenantMixin, Base):
    __tablename__ = "sales_invoice_taxes"
    invoice_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("sales_invoices.id"), primary_key=True)
    tax_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("taxes.id"), primary_key=True)
    tax_scope: Mapped[str] = mapped_column(Text, default="sale")
    tax_name: Mapped[str] = mapped_column(Text)
    tax_rate: Mapped[Decimal] = mapped_column(Numeric(9, 4))
    base_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))


class SalesInvoiceInstallment(IdMixin, TenantMixin, Base):
    __tablename__ = "sales_invoice_installments"
    invoice_id: Mapped[uuid.UUID] = fk("sales_invoices.id")
    seq: Mapped[int] = mapped_column(SmallInteger)
    due_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    amount_residual: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )
    invoice: Mapped[SalesInvoice] = relationship(back_populates="installments")


class CreditAllocation(IdMixin, TenantMixin, Base):
    """RC-23: aplicacion de una rectificativa confirmada a su factura original."""

    __tablename__ = "credit_allocations"
    credit_note_id: Mapped[uuid.UUID] = fk("sales_invoices.id")
    invoice_id: Mapped[uuid.UUID] = fk("sales_invoices.id")
    partner_id: Mapped[uuid.UUID] = fk("partners.id")
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[uuid.UUID | None] = opt_fk("users.id")
