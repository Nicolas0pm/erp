"""Catalogo de permisos del modulo core (codigo = modulo.recurso.accion)."""

CATALOG: dict[tuple[str, str], list[str]] = {
    ("core", "user"): ["view", "create", "edit", "export"],
    ("core", "role"): ["view", "create", "edit"],
    ("core", "company"): ["view", "create", "edit"],
    ("core", "audit"): ["view", "export"],
}
