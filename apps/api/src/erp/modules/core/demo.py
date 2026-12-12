"""Modo demostracion: identidad del usuario demo, rol de solo lectura y empresa demo (docs/03-api.md §1.1).

El usuario demo es un usuario de sistema sin contrasena utilizable (hash invalido: `verify_password` siempre
falla) cuyo email no admite login normal. Solo es miembro de la empresa demo. Se identifica por su email.
"""

from erp.shared.permission_catalog import all_permissions

DEMO_EMAIL = "demo@vivero.invalid"
DEMO_NAME = "Visitante (demo)"
DEMO_PASSWORD_HASH = "!"  # no es un hash Argon2 valido: ninguna contrasena lo verifica
DEMO_ROLE_NAME = "Demo (solo lectura)"
DEMO_ROLE_DESCRIPTION = "Consulta de todos los modulos sin modificar nada (acceso de demostracion)"
DEMO_COMPANY_TAX_ID = "DEMO-000.000.000-0"
DEMO_COMPANY_NAME = "Vivero Los Andes S.A.S."
DEMO_SEED_EMAIL = "seed@vivero.invalid"  # operador del seed: queda desactivado al terminar

# Datos sensibles que el rol demo NO ve aunque sean de lectura: usuarios, roles/permisos y auditoria
# (nombres y emails de personas reales, IP y rastro de acciones).
_DENIED_RESOURCES = {("core", "user"), ("core", "role"), ("core", "audit")}
_READ_ACTIONS = {"view", "export", "view_cost"}


def is_demo_email(email: str | None) -> bool:
    return bool(email) and (email or "").strip().lower() == DEMO_EMAIL


def demo_permission_codes() -> list[str]:
    """Todos los permisos de lectura, listado, exportacion y coste; ninguno de escritura ni de administracion."""
    return sorted(
        code
        for code, module, resource, action in all_permissions()
        if action in _READ_ACTIONS and (module, resource) not in _DENIED_RESOURCES
    )
