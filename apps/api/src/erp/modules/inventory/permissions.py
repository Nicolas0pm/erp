"""Catalogo de permisos de inventario (en esta fase solo almacenes; el resto llega en S3)."""

CATALOG: dict[tuple[str, str], list[str]] = {
    ("inventory", "warehouse"): ["view", "create", "edit"],
    ("inventory", "stock"): ["view", "approve", "export"],
    ("inventory", "adjustment"): ["view", "create", "edit", "approve", "cancel", "export"],
}
