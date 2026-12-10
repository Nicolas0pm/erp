"""Piezas de modelo comunes a los documentos comerciales (compras y ventas)."""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, Boolean, ForeignKey, Numeric, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from erp.shared.db import Auditable, IdMixin, StampMixin, TenantMixin, VersionedMixin


def fk(target: str) -> Mapped[uuid.UUID]:
    return mapped_column(Uuid(as_uuid=True), ForeignKey(target))


def opt_fk(target: str) -> Mapped[uuid.UUID | None]:
    return mapped_column(Uuid(as_uuid=True), ForeignKey(target), nullable=True)


class DocBase(IdMixin, TenantMixin, StampMixin, VersionedMixin, Auditable):
    """Cabecera de documento comercial (versionada, auditada)."""


class DocHeader(DocBase):
    """Documento numerado al crear."""

    series_id: Mapped[uuid.UUID] = fk("document_series.id")
    fiscal_year_id: Mapped[uuid.UUID] = fk("fiscal_years.id")
    number_seq: Mapped[int] = mapped_column(BigInteger)
    number: Mapped[str] = mapped_column(Text)


class CommercialFields:
    currency_code: Mapped[str] = mapped_column(String(3), ForeignKey("currencies.code"))
    exchange_rate: Mapped[Decimal] = mapped_column(Numeric(19, 6), default=Decimal(1))
    prices_include_tax: Mapped[bool] = mapped_column(Boolean)
    payment_term_id: Mapped[uuid.UUID | None] = opt_fk("payment_terms.id")
    payment_method_id: Mapped[uuid.UUID | None] = opt_fk("payment_methods.id")
    billing_address_id: Mapped[uuid.UUID | None] = opt_fk("partner_addresses.id")
    delivery_address_id: Mapped[uuid.UUID | None] = opt_fk("partner_addresses.id")
    notes: Mapped[str | None] = mapped_column(Text)
    internal_notes: Mapped[str | None] = mapped_column(Text)
    partner_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    amount_net: Mapped[Decimal] = mapped_column(Numeric(19, 4), default=Decimal(0))
    amount_tax: Mapped[Decimal] = mapped_column(Numeric(19, 4), default=Decimal(0))
    amount_total: Mapped[Decimal] = mapped_column(Numeric(19, 4), default=Decimal(0))
