"""RBAC: toda ruta exige sesion y permiso (RNF-SEG-004)."""

import re
import uuid

from sqlalchemy.orm import Session

from erp.modules.core.models import Membership, MembershipRole, User
from erp.shared.passwords import hash_password
from tests.conftest import PASSWORD, Api, World

API = "/api/v1"

PUBLIC = {
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/health/ready"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/password/forgot"),
    ("POST", "/api/v1/auth/password/reset"),
    ("POST", "/api/v1/auth/demo"),  # publica a proposito: sesion de solo lectura (tests/test_demo.py)
}
# Solo exigen sesion (datos propios o de la empresa activa que cualquier miembro ve)
SESSION_ONLY = {
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/logout"),
    ("POST", "/api/v1/auth/session/company"),
    ("POST", "/api/v1/auth/password/change"),
    ("GET", "/api/v1/companies/current"),
    ("GET", "/api/v1/companies/current/logo"),
    ("GET", "/api/v1/companies/current/settings"),
}


def _operations(client: Api) -> list[tuple[str, str]]:
    spec = client.get(f"{API}/openapi.json").json()
    ops = []
    for path, item in spec["paths"].items():
        for method in item:
            ops.append((method.upper(), path))
    return ops


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path).replace("/currencies/" + str(uuid.uuid4()), "/currencies/EUR")


def _empleado(db: Session, world: World) -> None:
    u = User(email="empleado@a.test", name="Empleado", password_hash=hash_password(PASSWORD))
    db.add(u)
    db.flush()
    m = Membership(company_id=world.company_a, user_id=u.id, is_default=True, is_active=True)
    db.add(m)
    db.flush()
    db.add(MembershipRole(company_id=world.company_a, membership_id=m.id, role_id=world.roles_a["Empleado"].id))
    db.commit()


def test_ninguna_ruta_es_accesible_sin_sesion(client: Api, world: World) -> None:
    ops = _operations(client)
    assert len(ops) > 90
    for method, path in ops:
        if (method, path) in PUBLIC:
            continue
        r = client.request(method, _concrete(path), json={} if method in {"POST", "PUT", "PATCH"} else None)
        assert r.status_code == 401, f"{method} {path} -> {r.status_code}"


def test_toda_ruta_declara_un_permiso_concreto(client: Api, world: World, db: Session) -> None:
    """Un usuario sin ningun permiso (rol Empleado) recibe 403 en todas las rutas salvo las de solo-sesion."""
    _empleado(db, world)
    client.login("empleado@a.test")
    me = client.get(f"{API}/auth/me").json()
    assert me["permissions"] == []
    ops = _operations(client)
    checked = 0
    for method, path in ops:
        if (method, path) in PUBLIC or (method, path) in SESSION_ONLY:
            continue
        r = client.request(method, _concrete(path), json={} if method in {"POST", "PUT", "PATCH"} else None)
        assert r.status_code == 403, f"{method} {path} no exige permiso ({r.status_code})"
        assert r.json()["code"] == "PERMISSION_DENIED"
        checked += 1
    assert checked > 80


def test_vendedor_tiene_acceso_parcial(client: Api, world: World) -> None:
    client.login("ventas@a.test")
    assert client.get(f"{API}/customers").status_code == 200
    assert client.get(f"{API}/suppliers").status_code == 200  # masterdata.%.view
    assert client.post(f"{API}/suppliers", json={"name": "x"}).status_code == 403
    assert client.get(f"{API}/users").status_code == 403
    assert client.get(f"{API}/inventory/warehouses").status_code == 200  # RC-13
    assert client.get(f"{API}/products").status_code == 200
    assert client.post(f"{API}/products", json={}).status_code == 403  # sin masterdata.product.create


def test_los_permisos_efectivos_dependen_de_la_empresa_activa(client: Api, world: World) -> None:
    # admin es Admin en A y B; seller solo existe en A
    client.login("admin@a.test")
    assert "core.company.edit" in client.get(f"{API}/auth/me").json()["permissions"]
    client.post(f"{API}/auth/session/company", json={"company_id": str(world.company_b)})
    assert "core.company.edit" in client.get(f"{API}/auth/me").json()["permissions"]
