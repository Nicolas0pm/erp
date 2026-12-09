"""Catalogo global de permisos y matriz de roles predefinidos (ADR-008, seed.sql).

Los modulos aun sin implementar (ventas, compras, tesoreria, informes) se declaran aqui para que
los roles sembrados ya incluyan sus permisos (coincide con db/seed.sql); al crear cada modulo, su
catalogo se movera a su `permissions.py`.
"""

import re

from erp.modules.core.permissions import CATALOG as CORE
from erp.modules.inventory.permissions import CATALOG as INVENTORY
from erp.modules.masterdata.permissions import CATALOG as MASTERDATA

_DOC = ["view", "create", "edit", "approve", "cancel", "export"]
PLANNED: dict[tuple[str, str], list[str]] = {
    ("sales", "quote"): _DOC,
    ("sales", "order"): _DOC,
    ("sales", "delivery"): _DOC,
    ("sales", "invoice"): _DOC,
    ("purchasing", "order"): _DOC,
    ("purchasing", "receipt"): _DOC,
    ("purchasing", "invoice"): _DOC,
    ("treasury", "payment"): ["view", "create", "create_inbound", "create_outbound", "cancel", "export"],
    ("reporting", "sales"): ["view"],
    ("reporting", "purchases"): ["view"],
    ("reporting", "stock"): ["view"],
    ("reporting", "dashboard"): ["view"],
}


def all_permissions() -> list[tuple[str, str, str, str]]:
    """(code, module, resource, action) en un orden estable."""
    out: list[tuple[str, str, str, str]] = []
    for cat in (CORE, MASTERDATA, INVENTORY, PLANNED):
        for (module, resource), actions in cat.items():
            for action in actions:
                out.append((f"{module}.{resource}.{action}", module, resource, action))
    return out


# Patrones con '%' como comodin (igual que LIKE en db/seed.sql).
DEFAULT_ROLES: dict[str, tuple[str, list[str]]] = {
    "Admin": ("Acceso total", ["%"]),
    "Gerente": (
        "Vision global y aprobaciones",
        [
            "%.%.view",
            "sales.%",
            "purchasing.%",
            "inventory.adjustment.approve",
            "masterdata.product.view_cost",
            "reporting.%",
        ],
    ),
    "Ventas": (
        "Ciclo de venta",
        [
            "masterdata.customer.%",
            "masterdata.%.view",
            "sales.%",
            "inventory.stock.view",
            "inventory.warehouse.view",
            "treasury.payment.view",
            "treasury.payment.create",
            "treasury.payment.create_inbound",
            "reporting.sales.view",
            "reporting.dashboard.view",
        ],
    ),
    "Compras": (
        "Ciclo de compra",
        [
            "masterdata.supplier.%",
            "masterdata.%.view",
            "masterdata.product.create",
            "masterdata.product.edit",
            "masterdata.product.view_cost",
            "masterdata.category.%",
            "purchasing.%",
            "inventory.stock.view",
            "inventory.warehouse.view",
            "treasury.payment.view",
            "treasury.payment.create",
            "treasury.payment.create_outbound",
            "reporting.purchases.view",
            "reporting.dashboard.view",
        ],
    ),
    "Almacén": (
        "Stock, recepciones y entregas",
        [
            "masterdata.product.%",
            "masterdata.category.%",
            "masterdata.%.view",
            "inventory.%",
            "sales.delivery.%",
            "sales.%.view",
            "purchasing.receipt.%",
            "purchasing.%.view",
            "reporting.stock.view",
            "reporting.dashboard.view",
        ],
    ),
    "Contabilidad": (
        "Impuestos y tesoreria",
        [
            "masterdata.%.view",
            "masterdata.tax.%",
            "masterdata.currency.%",
            "masterdata.uom.%",
            "masterdata.product.view_cost",
            "sales.%.view",
            "sales.invoice.export",
            "purchasing.%.view",
            "inventory.%.view",
            "treasury.%",
            "reporting.%",
        ],
    ),
    "RRHH": ("Fase 3", ["reporting.dashboard.view"]),
    "Empleado": ("Fase 3", []),
}


def _like(pattern: str) -> re.Pattern[str]:
    return re.compile("^" + ".*".join(re.escape(p) for p in pattern.split("%")) + "$")


def role_permission_codes(role_name: str) -> list[str]:
    _, patterns = DEFAULT_ROLES[role_name]
    regs = [_like(p) for p in patterns]
    return sorted(c for c, *_ in all_permissions() if any(r.match(c) for r in regs))
