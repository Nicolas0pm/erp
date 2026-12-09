"""Catalogo de permisos de maestros."""

CATALOG: dict[tuple[str, str], list[str]] = {
    ("masterdata", "customer"): ["view", "create", "edit", "export"],
    ("masterdata", "supplier"): ["view", "create", "edit", "export"],
    ("masterdata", "product"): ["view", "create", "edit", "export", "view_cost"],
    ("masterdata", "category"): ["view", "create", "edit"],
    ("masterdata", "uom"): ["view", "create", "edit"],
    ("masterdata", "tax"): ["view", "create", "edit"],
    ("masterdata", "currency"): ["view", "edit"],
    ("masterdata", "payment_term"): ["view", "create", "edit"],
    ("masterdata", "payment_method"): ["view", "create", "edit"],
}
