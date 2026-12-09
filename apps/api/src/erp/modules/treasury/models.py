"""Modelos de tesoreria minima (docs/06-modelo-datos.md §3.9, db/schema.sql). F1: solo pagos a proveedor."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Numeric, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from erp.shared.db import Auditable, Base, IdMixin, StampMixin, TenantMixin, VersionedMixin


class Payment(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "payments"
    __entity_type__ = "payment"
    series_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("document_series.id"))
    fiscal_year_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("fiscal_years.id"))
    number_seq: Mapped[int] = mapped_column(BigInteger)
    number: Mapped[str] = mapped_column(Text)
    direction: Mapped[str] = mapped_column(Text)
    partner_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("partners.id"))
    payment_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"))
    exchange_rate: Mapped[Decimal] = mapped_column(Numeric(19, 6), default=Decimal(1))
    payment_method_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("payment_methods.id"))
    reference: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="posted")
    bank_account_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    cancel_reason: Mapped[str | None] = mapped_column(Text)

    allocations: Mapped[list["PaymentAllocation"]] = relationship(
        back_populates="payment", cascade="all, delete-orphan", order_by="PaymentAllocation.created_at"
    )


class PaymentAllocation(IdMixin, TenantMixin, Base):
    """Asignacion de un pago a una factura. `sales_invoice_id` se activa con ventas (Fase C, RC-21)."""

    __tablename__ = "payment_allocations"
    payment_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("payments.id"))
    direction: Mapped[str] = mapped_column(Text)
    partner_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("partners.id"))
    sales_invoice_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    supplier_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("supplier_invoices.id")
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))

    payment: Mapped[Payment] = relationship(back_populates="allocations")
