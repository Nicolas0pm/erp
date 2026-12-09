"""Catalogo de permisos de compras."""

_DOC = ["view", "create", "edit", "approve", "cancel", "export"]
CATALOG: dict[tuple[str, str], list[str]] = {
    ("purchasing", "order"): _DOC,
    ("purchasing", "receipt"): _DOC,
    ("purchasing", "invoice"): _DOC,
}
