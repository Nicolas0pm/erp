"""Numeracion de documentos sin saltos (RF-NUC-006, ADR-010).

Se llama DENTRO de la transaccion que confirma el documento: la fila de `document_sequences` se
bloquea con SELECT ... FOR UPDATE; si la transaccion falla, el numero no se consume. Formato
`{prefijo}-{anio}-{numero con relleno}`. Los servicios no hacen commit por su cuenta (UoW).
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from erp.modules.core.models import DocumentSequence, DocumentSeries, FiscalYear
from erp.shared.context import get_ctx
from erp.shared.errors import conflict
from erp.shared.tenancy import TenantContextMissing


@dataclass(frozen=True)
class AssignedNumber:
    series_id: uuid.UUID
    fiscal_year_id: uuid.UUID
    number_seq: int
    number: str


def next_document_number(
    db: Session,
    document_type: str,
    doc_date: date,
    *,
    series_id: uuid.UUID | None = None,
    enforce_date_order: bool = False,
) -> AssignedNumber:
    ctx = get_ctx(db)
    if ctx is None or ctx.company_id is None:
        raise TenantContextMissing("numeracion sin empresa activa")
    company_id = ctx.company_id

    q = select(DocumentSeries).where(DocumentSeries.document_type == document_type, DocumentSeries.is_active.is_(True))
    q = q.where(DocumentSeries.id == series_id) if series_id else q.where(DocumentSeries.is_default.is_(True))
    series = db.execute(q).scalar_one_or_none()
    if series is None:
        raise conflict("SERIES_NOT_FOUND", "No hay una serie de numeracion activa para este documento")

    fy = db.execute(
        select(FiscalYear).where(
            FiscalYear.status == "open", FiscalYear.start_date <= doc_date, FiscalYear.end_date >= doc_date
        )
    ).scalar_one_or_none()
    if fy is None:
        raise conflict("NO_OPEN_FISCAL_YEAR", "No hay un ejercicio abierto para la fecha del documento")

    # La fila de secuencia se crea si no existe y se bloquea (serializa las confirmaciones de la serie).
    db.execute(
        insert(DocumentSequence)
        .values(company_id=company_id, series_id=series.id, fiscal_year_id=fy.id, updated_at=func.now())
        .on_conflict_do_nothing(index_elements=["series_id", "fiscal_year_id"])
    )
    seq = db.execute(
        select(DocumentSequence)
        .where(DocumentSequence.series_id == series.id, DocumentSequence.fiscal_year_id == fy.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()

    if enforce_date_order and seq.last_document_date is not None and doc_date < seq.last_document_date:
        raise conflict("DATE_BEFORE_LAST_INVOICE", "La fecha es anterior a la de la ultima factura de la serie")

    number_seq = seq.next_number
    db.execute(
        update(DocumentSequence)
        .where(DocumentSequence.series_id == series.id, DocumentSequence.fiscal_year_id == fy.id)
        .values(
            next_number=number_seq + 1,
            last_document_date=func.greatest(func.coalesce(DocumentSequence.last_document_date, doc_date), doc_date),
            updated_at=func.now(),
        )
        .execution_options(synchronize_session=False)
    )
    number = f"{series.prefix}-{fy.start_date.year}-{str(number_seq).zfill(series.padding)}"
    return AssignedNumber(series.id, fy.id, number_seq, number)
