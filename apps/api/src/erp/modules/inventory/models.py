"""Modelos de inventario (en esta fase solo almacenes; saldos y movimientos llegan en S3)."""

from sqlalchemy import Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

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
