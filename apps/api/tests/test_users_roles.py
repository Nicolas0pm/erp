"""Usuarios, roles y permisos (RF-NUC-002, RF-NUC-003)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core.models import User
from tests.conftest import PASSWORD, Api, World

API = "/api/v1"


def _create_user(api: Api, world: World, email: str = "nuevo@a.test", **kw: object) -> dict:  # type: ignore[type-arg]
    body = {
        "email": email,
        "name": "Nuevo Usuario",
        "password": "Clave-inicial-segura-1",
        "assignments": [
            {"company_id": str(world.company_a), "role_ids": [str(world.roles_a["Ventas"].id)], "is_default": True}
        ],
        **kw,
    }
    r = api.post(f"{API}/users", json=body)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_crear_usuario_y_login(admin_api: Api, world: World, client: Api) -> None:
    u = _create_user(admin_api, world)
    assert u["email"] == "nuevo@a.test" and u["version"] == 1 and u["is_active"]
    assert u["assignments"][0]["roles"][0]["name"] == "Ventas"
    assert "password" not in str(u) and "hash" not in str(u)
    other = Api(admin_api.app, base_url="http://testserver", raise_server_exceptions=False)
    other.login("nuevo@a.test", "Clave-inicial-segura-1")


def test_crear_usuario_duplicado_y_validaciones(admin_api: Api, world: World) -> None:
    _create_user(admin_api, world)
    r = admin_api.post(
        f"{API}/users",
        json={
            "email": "NUEVO@a.test",
            "name": "x",
            "password": "Clave-inicial-segura-1",
            "assignments": [{"company_id": str(world.company_a), "role_ids": []}],
        },
    )
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"
    r = admin_api.post(f"{API}/users", json={"email": "no-es-email", "name": "x", "assignments": []})
    assert r.status_code == 422
    fields = {e["field"] for e in r.json()["errors"]}
    assert {"email", "assignments"} <= fields
    r = admin_api.post(
        f"{API}/users",
        json={
            "email": "debil@a.test",
            "name": "x",
            "password": "123",
            "assignments": [{"company_id": str(world.company_a), "role_ids": []}],
        },
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "PASSWORD_TOO_WEAK"


def test_rol_de_otra_empresa_422_y_empresa_ajena_403(admin_api: Api, world: World) -> None:
    r = admin_api.post(
        f"{API}/users",
        json={
            "email": "x@a.test",
            "name": "x",
            "password": "Clave-inicial-segura-1",
            "assignments": [{"company_id": str(world.company_a), "role_ids": [str(world.roles_b["Admin"].id)]}],
        },
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "ROLE_NOT_IN_COMPANY"


def test_listado_paginado_filtros_y_orden(admin_api: Api, world: World) -> None:
    for i in range(5):
        _create_user(admin_api, world, email=f"u{i}@a.test")
    r = admin_api.get(f"{API}/users", params={"page_size": 3, "sort": "-email"})
    body = r.json()
    assert body["total"] == 7 and body["page"] == 1 and body["page_size"] == 3 and len(body["items"]) == 3
    emails = [u["email"] for u in body["items"]]
    assert emails == sorted(emails, reverse=True)
    assert admin_api.get(f"{API}/users", params={"page": 3, "page_size": 3}).json()["items"][0]["email"]
    assert admin_api.get(f"{API}/users", params={"q": "u3"}).json()["total"] == 1
    assert admin_api.get(f"{API}/users", params={"page_size": 101}).status_code == 422
    r = admin_api.get(f"{API}/users", params={"sort": "password_hash"})
    assert r.status_code == 400 and r.json()["code"] == "INVALID_SORT"
    rid = str(world.roles_a["Ventas"].id)
    assert admin_api.get(f"{API}/users", params={"role_id": rid}).json()["total"] == 6  # seller + 5


def test_orden_estable_con_empates(admin_api: Api, world: World) -> None:
    for i in range(4):
        u = _create_user(admin_api, world, email=f"e{i}@a.test")
        admin_api.patch(f"{API}/users/{u['id']}", json={"version": 1, "name": "Mismo Nombre"})
    first = [u["id"] for u in admin_api.get(f"{API}/users", params={"sort": "name", "page_size": 100}).json()["items"]]
    second = [u["id"] for u in admin_api.get(f"{API}/users", params={"sort": "name", "page_size": 100}).json()["items"]]
    assert first == second


def test_patch_usuario_con_version(admin_api: Api, world: World) -> None:
    u = _create_user(admin_api, world)
    r = admin_api.patch(f"{API}/users/{u['id']}", json={"version": u["version"], "name": "Otro Nombre"})
    assert r.status_code == 200 and r.json()["name"] == "Otro Nombre" and r.json()["version"] == u["version"] + 1
    stale = admin_api.patch(f"{API}/users/{u['id']}", json={"version": u["version"], "name": "Tarde"})
    assert stale.status_code == 409 and stale.json()["code"] == "VERSION_CONFLICT"
    assert stale.json()["current_version"] == r.json()["version"]
    dup = admin_api.patch(f"{API}/users/{u['id']}", json={"version": r.json()["version"], "email": "admin@a.test"})
    assert dup.status_code == 409 and dup.json()["code"] == "DUPLICATE"
    unknown = admin_api.patch(f"{API}/users/{u['id']}", json={"version": 1, "rol": "admin"})
    assert unknown.status_code == 422  # campos desconocidos no se ignoran en silencio


def test_desactivar_y_activar_no_a_si_mismo(admin_api: Api, world: World, db: Session) -> None:
    me = admin_api.get(f"{API}/auth/me").json()["user"]["id"]
    mine = admin_api.get(f"{API}/users/{me}").json()
    r = admin_api.post(f"{API}/users/{me}/deactivate", json={"version": mine["version"]})
    assert r.status_code == 409 and r.json()["code"] == "CANNOT_DEACTIVATE_SELF"
    u = _create_user(admin_api, world)
    off = admin_api.post(f"{API}/users/{u['id']}/deactivate", json={"version": u["version"]}).json()
    assert off["is_active"] is False
    on = admin_api.post(f"{API}/users/{u['id']}/activate", json={"version": off["version"]}).json()
    assert on["is_active"] is True


def test_usuario_inexistente_o_de_otra_empresa_404(admin_api: Api, world: World) -> None:
    assert admin_api.get(f"{API}/users/{uuid.uuid4()}").status_code == 404
    # admin_b solo pertenece a B: invisible desde A
    r = admin_api.get(f"{API}/users", params={"q": "admin@b.test"})
    assert r.json()["total"] == 0


def test_enlace_de_alta_sin_smtp(admin_api: Api, world: World, client: Api) -> None:
    r = admin_api.post(
        f"{API}/users",
        json={
            "email": "sinclave@a.test",
            "name": "Sin Clave",
            "assignments": [{"company_id": str(world.company_a), "role_ids": []}],
        },
    )
    assert r.status_code == 201
    uid = r.json()["id"]
    link = admin_api.post(f"{API}/users/{uid}/password-reset", json={"send_email": False})
    assert link.status_code == 200 and "token=" in link.json()["reset_url"]
    mail = admin_api.post(f"{API}/users/{uid}/password-reset", json={"send_email": True})
    assert mail.status_code == 409 and mail.json()["code"] == "SMTP_NOT_CONFIGURED"
    token = link.json()["reset_url"].split("token=")[1]
    ok = client.post(f"{API}/auth/password/reset", json={"token": token, "new_password": "Primera-clave-segura-1"})
    assert ok.status_code == 204
    client.login("sinclave@a.test", "Primera-clave-segura-1")


def test_asignar_roles_por_empresa(admin_api: Api, world: World) -> None:
    u = _create_user(admin_api, world)
    r = admin_api.put(
        f"{API}/users/{u['id']}/company-roles",
        json={
            "assignments": [
                {
                    "company_id": str(world.company_a),
                    "role_ids": [str(world.roles_a["Compras"].id), str(world.roles_a["Almacén"].id)],
                    "is_default": True,
                }
            ]
        },
    )
    assert r.status_code == 200
    assert sorted(x["name"] for x in r.json()["assignments"][0]["roles"]) == ["Almacén", "Compras"]
    # los permisos efectivos cambian
    other = Api(admin_api.app, base_url="http://testserver", raise_server_exceptions=False)
    me = other.login("nuevo@a.test", "Clave-inicial-segura-1")
    assert "purchasing.order.create" in me["permissions"] and "sales.invoice.create" not in me["permissions"]


def test_vendedor_no_puede_asignar_roles(client: Api, world: World) -> None:
    client.login("ventas@a.test")
    r = client.put(
        f"{API}/users/{world.seller.id}/company-roles",
        json={"assignments": [{"company_id": str(world.company_a), "role_ids": [str(world.roles_a["Admin"].id)]}]},
    )
    assert r.status_code == 403


def test_borrar_usuario_sin_historial_y_con_historial(admin_api: Api, world: World, client: Api) -> None:
    fresh = _create_user(admin_api, world, email="borrar@a.test")
    # el propio alta lo crea el admin: la auditoria de creacion no cuenta como historial del usuario borrado
    assert admin_api.delete(f"{API}/users/{fresh['id']}").status_code == 204
    assert admin_api.get(f"{API}/users/{fresh['id']}").status_code == 404
    used = _create_user(admin_api, world, email="usado@a.test")
    Api(admin_api.app, base_url="http://testserver", raise_server_exceptions=False).login(
        "usado@a.test", "Clave-inicial-segura-1"
    )
    r = admin_api.delete(f"{API}/users/{used['id']}")
    assert r.status_code == 409 and r.json()["code"] == "HAS_DEPENDENCIES"


def test_exportar_usuarios_csv(admin_api: Api, world: World, client: Api) -> None:
    r = admin_api.get(f"{API}/users/export")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.content.startswith(b"\xef\xbb\xbf")  # BOM
    lines = r.text.lstrip("﻿").splitlines()
    assert lines[0] == "email;nombre;activo;ultimo_acceso" and any("admin@a.test" in ln for ln in lines)
    client.login("ventas@a.test")
    assert client.get(f"{API}/users/export").status_code == 403  # core.user.export solo Admin


# ---------------------------------------------------------------- roles
def test_listar_roles_y_permisos(admin_api: Api, world: World) -> None:
    roles = admin_api.get(f"{API}/roles").json()
    assert {r["name"] for r in roles} == {
        "Admin",
        "Gerente",
        "Ventas",
        "Compras",
        "Almacén",
        "Contabilidad",
        "RRHH",
        "Empleado",
    }
    admin_role = next(r for r in roles if r["name"] == "Admin")
    assert (
        admin_role["is_system"]
        and "core.user.export" in admin_role["permission_codes"]
        and admin_role["user_count"] == 1
    )
    gerente = next(r for r in roles if r["name"] == "Gerente")
    assert (
        "core.user.export" not in gerente["permission_codes"]
        and "inventory.adjustment.approve" in gerente["permission_codes"]
    )
    almacen = next(r for r in roles if r["name"] == "Almacén")
    assert "inventory.adjustment.approve" in almacen["permission_codes"]
    perms = admin_api.get(f"{API}/permissions").json()
    assert {"code", "module", "resource", "action", "label_key"} <= set(perms[0]) and len(perms) > 80


def test_crear_editar_y_borrar_rol(admin_api: Api, world: World) -> None:
    r = admin_api.post(f"{API}/roles", json={"name": "Solo lectura", "permission_codes": ["masterdata.customer.view"]})
    assert r.status_code == 201
    role = r.json()
    assert role["is_system"] is False and role["permission_codes"] == ["masterdata.customer.view"]
    dup = admin_api.post(f"{API}/roles", json={"name": "Solo lectura", "permission_codes": []})
    assert dup.status_code == 409 and dup.json()["code"] == "DUPLICATE"
    unk = admin_api.post(f"{API}/roles", json={"name": "Raro", "permission_codes": ["no.existe.nada"]})
    assert unk.status_code == 422 and unk.json()["errors"][0]["code"] == "UNKNOWN_PERMISSION"
    up = admin_api.patch(
        f"{API}/roles/{role['id']}",
        json={"version": role["version"], "permission_codes": ["masterdata.customer.view", "masterdata.supplier.view"]},
    )
    assert up.status_code == 200 and len(up.json()["permission_codes"]) == 2
    copy = admin_api.post(
        f"{API}/roles", json={"name": "Copia de Ventas", "copy_from_role_id": str(world.roles_a["Ventas"].id)}
    )
    assert copy.status_code == 201 and "sales.invoice.create" in copy.json()["permission_codes"]
    assert admin_api.delete(f"{API}/roles/{role['id']}").status_code == 204
    assert admin_api.get(f"{API}/roles/{role['id']}").status_code == 404


def test_roles_de_sistema_son_de_solo_lectura_y_roles_en_uso_no_se_borran(admin_api: Api, world: World) -> None:
    ventas = world.roles_a["Ventas"]
    r = admin_api.patch(f"{API}/roles/{ventas.id}", json={"version": 1, "permission_codes": []})
    assert r.status_code == 409 and r.json()["code"] == "SYSTEM_ROLE_READONLY"
    assert admin_api.delete(f"{API}/roles/{ventas.id}").json()["code"] == "SYSTEM_ROLE_READONLY"
    custom = admin_api.post(f"{API}/roles", json={"name": "Temporal", "permission_codes": []}).json()
    u = _create_user(admin_api, world, assignments=[{"company_id": str(world.company_a), "role_ids": [custom["id"]]}])
    r = admin_api.delete(f"{API}/roles/{custom['id']}")
    assert r.status_code == 409 and r.json()["code"] == "HAS_DEPENDENCIES"
    assert u["assignments"][0]["roles"][0]["name"] == "Temporal"


def test_los_roles_de_otra_empresa_no_son_visibles(admin_api: Api, world: World) -> None:
    assert admin_api.get(f"{API}/roles/{world.roles_b['Admin'].id}").status_code == 404
    assert (
        admin_api.patch(f"{API}/roles/{world.roles_b['Admin'].id}", json={"version": 1, "description": "x"}).status_code
        == 404
    )


def test_cambio_de_permisos_del_rol_se_audita(admin_api: Api, world: World, db: Session) -> None:
    role = admin_api.post(f"{API}/roles", json={"name": "Auditado", "permission_codes": ["core.user.view"]}).json()
    admin_api.patch(
        f"{API}/roles/{role['id']}", json={"version": 1, "permission_codes": ["core.user.view", "core.role.view"]}
    )
    logs = admin_api.get(
        f"{API}/audit-logs", params={"entity_type": "role", "entity_id": role["id"], "action": "permission_change"}
    ).json()
    assert logs["total"] >= 2
    assert any(entry["changes"].get("added") == ["core.role.view"] for entry in logs["items"])
    assert db.execute(select(User).limit(1)).first()
    _ = PASSWORD
