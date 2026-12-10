"""Catalogo de permisos de ventas."""

_DOC = ["view", "create", "edit", "approve", "cancel", "export"]
CATALOG: dict[tuple[str, str], list[str]] = {
    ("sales", "quote"): _DOC,
    ("sales", "order"): _DOC,
    ("sales", "delivery"): _DOC,
    ("sales", "invoice"): _DOC,
}
