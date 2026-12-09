"""Catalogo de permisos de tesoreria minima (F1: pagos a proveedor; cobros llegan con ventas)."""

CATALOG: dict[tuple[str, str], list[str]] = {
    ("treasury", "payment"): ["view", "create", "create_inbound", "create_outbound", "cancel", "export"],
}
