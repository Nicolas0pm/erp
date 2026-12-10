"""Exportacion CSV en streaming (arquitectura 6.3): UTF-8 con BOM, separador ';', decimales segun locale."""

import csv
import io
from collections.abc import Callable, Iterator, Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from fastapi.responses import StreamingResponse
from sqlalchemy import Select
from sqlalchemy.orm import Session

CHUNK = 500


def _fmt(v: Any, decimal_comma: bool) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, Decimal):
        s = format(v, "f")
        return s.replace(".", ",") if decimal_comma else s
    if isinstance(v, datetime | date):
        return v.isoformat()
    s = str(v)
    # Evita inyeccion de formulas en hojas de calculo
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r", "|") and not _is_number(s) else s


def _is_number(s: str) -> bool:
    try:
        Decimal(s.replace(",", "."))
    except Exception:
        return False
    return True


def csv_response(
    db: Session,
    stmt: Select[Any],
    columns: Sequence[tuple[str, Callable[[Any], Any]]],
    filename: str,
    *,
    locale: str = "es-ES",
    scalars: bool = True,
) -> StreamingResponse:
    comma = locale.lower().startswith("es")

    bind = db.get_bind()
    info = dict(db.info)

    def rows() -> Iterator[str]:
        # Sesion propia: la de la peticion se cierra (commit) antes de empezar el streaming.
        s = Session(bind=bind, expire_on_commit=False, join_transaction_mode="create_savepoint")
        s.info.update(info)
        try:
            yield from _rows(s)
        finally:
            s.close()

    def _rows(s: Session) -> Iterator[str]:
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
        w.writerow([h for h, _ in columns])
        yield "﻿" + buf.getvalue()
        offset = 0
        while True:
            res = s.execute(stmt.limit(CHUNK).offset(offset))
            chunk = list(res.scalars().unique().all()) if scalars else list(res.all())
            if not chunk:
                return
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
            for item in chunk:
                w.writerow([_fmt(get(item), comma) for _, get in columns])
            yield buf.getvalue()
            offset += CHUNK

    return StreamingResponse(
        rows(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
