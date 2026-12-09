"""Modelos de inventario (docs/06-modelo-datos.md §3, db/schema.sql). Solo uso interno del modulo."""

import uuid
from datetime import date, datetime
from decimal import Decimal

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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from erp.shared.db import Auditable, Base, IdMixin, StampMixin, TenantMixin, VersionedMixin


class Warehouse(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "warehouses"
    __entity_type__ = "warehouse"
    code: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    street: Mapped[str | None] = mapped_column(Text)
    street2: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    postal_code: Mapped[str | None] = mapped_column(Text)
    province: Mapped[str | None] = mapped_column(Text)
    country_code: Mapped[str | None] = mapped_column(String(2))
    allow_negative_stock: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


# ---------------------------------------------------------------------------- saldos y movimientos
class ProductCost(TenantMixin, Base):
    """Coste medio ponderado por producto y empresa (ADR-011, RC-05). Lo mantiene fn_record_stock_move."""

    __tablename__ = "product_costs"
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id"), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("products.id"), primary_key=True)
    avg_cost: Mapped[Decimal] = mapped_column(Numeric(19, 6), default=Decimal(0))
    qty_total: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=Decimal(0))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StockLevel(TenantMixin, Base):
    """Saldo materializado producto x almacen (cache transaccional de SUM(stock_moves))."""

    __tablename__ = "stock_levels"
    company_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("companies.id"), primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("products.id"), primary_key=True)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("warehouses.id"), primary_key=True)
    qty_on_hand: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=Decimal(0))
    qty_reserved: Mapped[Decimal] = mapped_column(Numeric(18, 6), default=Decimal(0))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StockMove(IdMixin, TenantMixin, Base):
    """Movimiento INMUTABLE (trigger + sin UPDATE/DELETE para erp_app). Solo se inserta via fn_record_stock_move."""

    __tablename__ = "stock_moves"
    seq: Mapped[int] = mapped_column(BigInteger, server_default=FetchedValue())
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("products.id"))
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("warehouses.id"))
    move_type: Mapped[str] = mapped_column(Text)
    direction: Mapped[int] = mapped_column(SmallInteger, server_default=FetchedValue())
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(19, 6))
    total_value: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    avg_cost_after: Mapped[Decimal] = mapped_column(Numeric(19, 6))
    move_date: Mapped[date] = mapped_column(Date)
    source_type: Mapped[str] = mapped_column(Text)
    source_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True))
    source_line_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    reversed_move_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))


class InventoryAdjustment(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable, Base):
    __tablename__ = "inventory_adjustments"
    __entity_type__ = "inventory_adjustment"
    series_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("document_series.id"))
    fiscal_year_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("fiscal_years.id"))
    number_seq: Mapped[int] = mapped_column(BigInteger)
    number: Mapped[str] = mapped_column(Text)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("warehouses.id"))
    adjustment_date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="draft")
    notes: Mapped[str | None] = mapped_column(Text)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))

    lines: Mapped[list["InventoryAdjustmentLine"]] = relationship(
        back_populates="adjustment", cascade="all, delete-orphan", order_by="InventoryAdjustmentLine.line_no"
    )


class InventoryAdjustmentLine(IdMixin, TenantMixin, Auditable, Base):
    __tablename__ = "inventory_adjustment_lines"
    __entity_type__ = "inventory_adjustment_line"
    __audit_parent__ = ("adjustment", "inventory_adjustment")
    adjustment_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("inventory_adjustments.id"))
    line_no: Mapped[int] = mapped_column(Integer)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("products.id"))
    quantity_delta: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(19, 6))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), server_onupdate=FetchedValue()
    )

    adjustment: Mapped[InventoryAdjustment] = relationship(back_populates="lines")
