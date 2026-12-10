"""Generacion de PDF con Jinja2 + WeasyPrint (RF-VEN-011). Se regenera siempre desde la instantanea del documento
(RC-24: no se guarda el PDF). WeasyPrint necesita las librerias nativas Pango/HarfBuzz del sistema (ver README)."""

from decimal import Decimal
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATES = Path(__file__).resolve().parent.parent / "templates" / "pdf"

# Textos (por ahora solo es-ES; punto de enganche para locales/ en la UI de F2)
TEXTS: dict[str, dict[str, str]] = {
    "es": {
        "number": "N.", "date": "Fecha", "draft": "BORRADOR", "description": "Descripcion", "quantity": "Cantidad",
        "price": "Precio", "discount": "Dto.", "net": "Importe", "subtotal": "Base imponible", "total": "Total",
        "base": "base", "installments": "Vencimientos", "notes": "Observaciones",
    }
}  # fmt: skip


def _money(v: Any) -> str:
    d = Decimal(str(v))
    s = f"{d:,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def _qty(v: Any) -> str:
    d = Decimal(str(v)).normalize()
    s = f"{d:f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s.replace(".", ",")


def render_pdf(context: dict[str, Any], locale: str = "es") -> bytes:
    from weasyprint import HTML, URLFetcher  # import perezoso: carga las librerias nativas solo al usarlo

    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
    env.filters["money"] = _money
    env.filters["qty"] = _qty
    html = env.get_template("document.html").render(t=TEXTS[locale], **context)
    # Defensa en profundidad: ningun recurso externo (file://, http://...) se carga al renderizar; solo data:
    return bytes(HTML(string=html, url_fetcher=URLFetcher(allowed_protocols=["data"])).write_pdf())
