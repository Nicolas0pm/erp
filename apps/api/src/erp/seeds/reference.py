"""Datos de referencia idempotentes: catalogo de permisos y monedas ISO (S2.5)."""

from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from erp.modules.core.models import Currency, Permission
from erp.shared.permission_catalog import all_permissions

# (codigo ISO 4217, nombre, simbolo, decimales)
CURRENCIES: list[tuple[str, str, str, int]] = [
    ("EUR", "Euro", "€", 2), ("USD", "Dolar estadounidense", "$", 2), ("GBP", "Libra esterlina", "£", 2),
    ("CHF", "Franco suizo", "CHF", 2), ("JPY", "Yen japones", "¥", 0), ("CNY", "Yuan renminbi", "¥", 2),
    ("CAD", "Dolar canadiense", "CA$", 2), ("AUD", "Dolar australiano", "A$", 2), ("NZD", "Dolar neozelandes", "NZ$", 2),
    ("SEK", "Corona sueca", "kr", 2), ("NOK", "Corona noruega", "kr", 2), ("DKK", "Corona danesa", "kr", 2),
    ("PLN", "Zloty polaco", "zł", 2), ("CZK", "Corona checa", "Kč", 2), ("HUF", "Forinto hungaro", "Ft", 2),
    ("RON", "Leu rumano", "lei", 2), ("BGN", "Lev bulgaro", "лв", 2), ("TRY", "Lira turca", "₺", 2),
    ("RUB", "Rublo ruso", "₽", 2), ("UAH", "Grivna ucraniana", "₴", 2), ("ISK", "Corona islandesa", "kr", 0),
    ("MXN", "Peso mexicano", "MX$", 2), ("ARS", "Peso argentino", "AR$", 2), ("CLP", "Peso chileno", "CLP", 0),
    ("COP", "Peso colombiano", "COL$", 2), ("PEN", "Sol peruano", "S/", 2), ("UYU", "Peso uruguayo", "$U", 2),
    ("BRL", "Real brasileno", "R$", 2), ("BOB", "Boliviano", "Bs", 2), ("PYG", "Guarani", "₲", 0),
    ("DOP", "Peso dominicano", "RD$", 2), ("CRC", "Colon costarricense", "₡", 2), ("GTQ", "Quetzal", "Q", 2),
    ("INR", "Rupia india", "₹", 2), ("KRW", "Won surcoreano", "₩", 0), ("SGD", "Dolar de Singapur", "S$", 2),
    ("HKD", "Dolar de Hong Kong", "HK$", 2), ("THB", "Baht tailandes", "฿", 2), ("IDR", "Rupia indonesia", "Rp", 2),
    ("MYR", "Ringgit malayo", "RM", 2), ("PHP", "Peso filipino", "₱", 2), ("AED", "Dirham de los EAU", "AED", 2),
    ("SAR", "Riyal saudi", "SAR", 2), ("ILS", "Nuevo shekel", "₪", 2), ("ZAR", "Rand sudafricano", "R", 2),
    ("EGP", "Libra egipcia", "E£", 2), ("MAD", "Dirham marroqui", "MAD", 2), ("NGN", "Naira", "₦", 2),
]  # fmt: skip


def sync_permissions(bind: Session | Connection) -> int:
    rows: list[dict[str, Any]] = [
        {"code": c, "module": m, "resource": r, "action": a, "label_key": f"perm.{c}"}
        for c, m, r, a in all_permissions()
    ]
    bind.execute(insert(Permission).values(rows).on_conflict_do_nothing(index_elements=["code"]))
    return len(rows)


def sync_currencies(bind: Session | Connection) -> int:
    rows = [{"code": c, "name": n, "symbol": s, "decimals": d} for c, n, s, d in CURRENCIES]
    bind.execute(insert(Currency).values(rows).on_conflict_do_nothing(index_elements=["code"]))
    return len(rows)


def sync_reference_data(bind: Session | Connection) -> None:
    sync_currencies(bind)
    sync_permissions(bind)
