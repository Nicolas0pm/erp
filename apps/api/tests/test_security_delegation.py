"""Auditoria de seguridad S1, S2, S5, S10: delegacion de permisos y toma de cuentas."""

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.config import get_settings
from erp.modules.core.models import AuditLog, User
from tests.conftest import PASSWORD, Api, World, make_api
from tests.factories import user_with_role

API = "/api/v1"


def _role(api: Api, name: str, codes: list[str], copy_from: object = None) -> dict:  # type: ignore[type-arg]
    r = api.post(
        f"{API}/roles",
        json={"name": name, "permission_codes": codes, "copy_from_role_id": str(copy_from) if copy_from else None},
    )
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def _assign(api: Api, uid: object, *pairs: tuple[object, list[object]], expect: int = 200) -> dict:  # type: ignore[type-arg]
    body = {"assignments": [{"company_id": str(c), "role_ids": [str(r) for r in rs]} for c, rs in pairs]}
    r = api.put(f"{API}/users/{uid}/company-roles", json=body)
    assert r.status_code == expect, r.text
    return r.json()  # type: ignore[no-any-return]


def _uid(db: Session, email: str) -> str:
    return str(db.execute(select(User.id).where(User.email == email)).scalar_one())


@pytest.fixture
def hr(admin_api: Api, world: World, db: Session) -> Api:
    """Gestor de usuarios de A (core.user.*) sin permisos de roles ni de ventas."""
    role = _role(
        admin_api,
        "GestorUsuarios",
        ["core.user.view", "core.user.edit", "core.user.create"],
        world.roles_a["Ventas"].id,
    )
    user_with_role(db, world, "hr@a.test", "Ventas")
    uid = _uid(db, "hr@a.test")
    _assign(admin_api, uid, (world.company_a, [role["id"]]))
    api = make_api(admin_api.app)
    api.login("hr@a.test")
    return api


@pytest.fixture
def victim(admin_api: Api, world: World, db: Session) -> str:
    """Usuario Ventas en A que ademas es miembro de B (empresa donde hr no es nadie)."""
    user_with_role(db, world, "victima@a.test", "Ventas")
    uid = _uid(db, "victima@a.test")
    _assign(
        admin_api, uid, (world.company_a, [world.roles_a["Ventas"].id]), (world.company_b, [world.roles_b["Ventas"].id])
    )
    return uid


# ------------------------------------------------------------------ S1
def test_s1_no_se_resetea_la_contrasena_de_un_usuario_de_otra_empresa(hr: Api, victim: str) -> None:
    r = hr.post(f"{API}/users/{victim}/password-reset", json={"send_email": False})
    assert r.status_code == 403 and r.json()["code"] == "USER_IN_OTHER_COMPANY"
    assert "reset_url" not in r.text


def test_s1_no_se_cambia_el_email_ni_se_desactiva_a_un_usuario_de_otra_empresa(hr: Api, victim: str) -> None:
    u = hr.get(f"{API}/users/{victim}").json()
    r = hr.patch(f"{API}/users/{victim}", json={"version": u["version"], "email": "robada@evil.test"})
    assert r.status_code == 403 and r.json()["code"] == "USER_IN_OTHER_COMPANY"
    r = hr.post(f"{API}/users/{victim}/deactivate", json={"version": u["version"]})
    assert r.status_code == 403 and r.json()["code"] == "USER_IN_OTHER_COMPANY"
    # el nombre si se puede editar (no compromete la cuenta)
    assert hr.patch(f"{API}/users/{victim}", json={"version": u["version"], "name": "Otro"}).status_code == 200


def test_s1_no_se_toma_la_cuenta_de_quien_tiene_mas_permisos(
    admin_api: Api, hr: Api, world: World, db: Session
) -> None:
    user_with_role(db, world, "gerente@a.test", "Gerente")
    gid = _uid(db, "gerente@a.test")
    r = hr.post(f"{API}/users/{gid}/password-reset", json={"send_email": False})
    assert r.status_code == 403 and r.json()["code"] == "TARGET_MORE_PRIVILEGED"
    u = hr.get(f"{API}/users/{gid}").json()
    r = hr.patch(f"{API}/users/{gid}", json={"version": u["version"], "email": "x@evil.test"})
    assert r.status_code == 403 and r.json()["code"] == "TARGET_MORE_PRIVILEGED"


def test_s1_si_domina_puede_resetear_cambiar_email_y_desactivar(hr: Api, world: World) -> None:
    sid = str(world.seller.id)
    assert "reset_url" in hr.post(f"{API}/users/{sid}/password-reset", json={"send_email": False}).json()
    u = hr.get(f"{API}/users/{sid}").json()
    r = hr.patch(f"{API}/users/{sid}", json={"version": u["version"], "email": "nueva@a.test"})
    assert r.status_code == 200
    r = hr.post(f"{API}/users/{sid}/deactivate", json={"version": r.json()["version"]})
    assert r.status_code == 200 and r.json()["is_active"] is False


def test_s1_el_admin_de_ambas_empresas_si_puede_y_audita_en_las_dos(
    admin_api: Api, victim: str, world: World, db: Session
) -> None:
    r = admin_api.post(f"{API}/users/{victim}/password-reset", json={"send_email": False})
    assert r.status_code == 200 and r.json()["reset_url"]
    rows = (
        db.execute(
            select(AuditLog.company_id)
            .where(AuditLog.action == "password_reset_requested")
            .execution_options(skip_tenant=True)
        )
        .scalars()
        .all()
    )
    assert world.company_a in rows and world.company_b in rows


def test_s1_con_smtp_el_enlace_nunca_se_devuelve_al_admin(
    admin_api: Api, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp.test")
    monkeypatch.setattr("erp.modules.core.users_service.send_mail", lambda to, subject, body: sent.append(body) or True)
    r = admin_api.post(f"{API}/users/{world.seller.id}/password-reset", json={"send_email": False})
    assert r.status_code == 200 and r.json()["reset_url"] is None
    assert len(sent) == 1 and "token=" in sent[0]


# ------------------------------------------------------------------ S2
def test_s2_no_se_crea_un_rol_con_permisos_que_no_se_tienen(admin_api: Api, world: World, db: Session) -> None:
    editor = _role(
        admin_api, "EditorRoles", ["core.role.view", "core.role.edit", "core.role.create", "sales.order.view"]
    )
    user_with_role(db, world, "ed@a.test", "Ventas")
    _assign(admin_api, _uid(db, "ed@a.test"), (world.company_a, [editor["id"]]))
    ed = make_api(admin_api.app)
    ed.login("ed@a.test")
    r = ed.post(f"{API}/roles", json={"name": "Poderoso", "permission_codes": ["core.user.edit"]})
    assert r.status_code == 403 and r.json()["code"] == "CANNOT_GRANT" and r.json()["codes"] == ["core.user.edit"]
    # copiar el rol Admin tampoco vale
    r = ed.post(
        f"{API}/roles",
        json={"name": "Copia", "permission_codes": [], "copy_from_role_id": str(world.roles_a["Admin"].id)},
    )
    assert r.status_code == 403 and r.json()["code"] == "CANNOT_GRANT"
    ok = ed.post(f"{API}/roles", json={"name": "Propio", "permission_codes": ["sales.order.view"]})
    assert ok.status_code == 201


def test_s2_no_se_edita_un_rol_propio_ni_se_amplia_con_permisos_ajenos(
    admin_api: Api, world: World, db: Session
) -> None:
    editor = _role(admin_api, "EditorRoles", ["core.role.view", "core.role.edit", "core.role.create"])
    other = _role(admin_api, "Otro", ["core.role.view"])
    user_with_role(db, world, "ed@a.test", "Ventas")
    _assign(admin_api, _uid(db, "ed@a.test"), (world.company_a, [editor["id"]]))
    ed = make_api(admin_api.app)
    ed.login("ed@a.test")
    # rol propio: ni siquiera con permisos que ya tiene
    r = ed.patch(f"{API}/roles/{editor['id']}", json={"version": editor["version"], "description": "x"})
    assert r.status_code == 403 and r.json()["code"] == "CANNOT_EDIT_OWN_ROLES"
    # rol ajeno: no se le anaden permisos que el actor no tiene
    r = ed.patch(
        f"{API}/roles/{other['id']}", json={"version": other["version"], "permission_codes": ["core.user.edit"]}
    )
    assert r.status_code == 403 and r.json()["code"] == "CANNOT_GRANT"
    r = ed.patch(
        f"{API}/roles/{other['id']}",
        json={"version": other["version"], "permission_codes": ["core.role.view", "core.role.edit"]},
    )
    assert r.status_code == 200


def test_s2_no_se_asigna_ni_se_retira_un_rol_con_permisos_superiores(admin_api: Api, world: World, db: Session) -> None:
    editor = _role(admin_api, "EditorRoles", ["core.role.view", "core.role.edit", "core.user.view"])
    user_with_role(db, world, "ed@a.test", "Ventas")
    ed_id = _uid(db, "ed@a.test")
    _assign(admin_api, ed_id, (world.company_a, [editor["id"]]))
    ed = make_api(admin_api.app)
    ed.login("ed@a.test")
    # autoconcederse Admin
    _assign(ed, ed_id, (world.company_a, [editor["id"], world.roles_a["Admin"].id]), expect=403)
    # asignar Admin a un tercero
    sid = str(world.seller.id)
    _assign(ed, sid, (world.company_a, [world.roles_a["Admin"].id]), expect=403)
    # retirar el rol (superior) de un tercero: seller tiene Ventas, que el editor no posee
    _assign(ed, sid, (world.company_a, []), expect=403)
    # lo que si tiene, si puede darlo
    out = _assign(ed, sid, (world.company_a, [world.roles_a["Ventas"].id, editor["id"]]), expect=200)
    assert len(out["assignments"][0]["roles"]) == 2


# ------------------------------------------------------------------ S10
def test_s10_asignar_a_un_usuario_una_empresa_distinta_de_la_activa(admin_api: Api, world: World, db: Session) -> None:
    out = _assign(
        admin_api,
        str(world.seller.id),
        (world.company_a, [world.roles_a["Ventas"].id]),
        (world.company_b, [world.roles_b["Ventas"].id]),
    )
    assert {a["company_id"] for a in out["assignments"]} == {str(world.company_a), str(world.company_b)}
    # el actor sin permisos en la empresa destino no puede
    admin_b = make_api(admin_api.app)
    admin_b.login("admin@b.test")
    _assign(admin_b, str(world.seller.id), (world.company_a, [world.roles_a["Ventas"].id]), expect=403)


def test_s10_crear_usuario_con_asignacion_en_otra_empresa(admin_api: Api, world: World) -> None:
    r = admin_api.post(
        f"{API}/users",
        json={
            "email": "dos@a.test",
            "name": "Dos Empresas",
            "password": "Clave-inicial-segura-1",
            "assignments": [
                {"company_id": str(world.company_a), "role_ids": [str(world.roles_a["Ventas"].id)], "is_default": True},
                {"company_id": str(world.company_b), "role_ids": [str(world.roles_b["Ventas"].id)]},
            ],
        },
    )
    assert r.status_code == 201 and len(r.json()["assignments"]) == 2


# ------------------------------------------------------------------ S5
def test_s5_cuenta_bloqueada_inexistente_y_clave_erronea_responden_igual(client: Api, world: World) -> None:
    def attempt(email: str, pw: str) -> tuple[int, dict]:  # type: ignore[type-arg]
        r = client.post(f"{API}/auth/login", json={"email": email, "password": pw})
        body = r.json()
        body.pop("request_id", None)
        return r.status_code, body

    for _ in range(5):
        client.post(f"{API}/auth/login", json={"email": "ventas@a.test", "password": "incorrecta-123"})
    locked = attempt("ventas@a.test", PASSWORD)  # con la clave correcta pero bloqueada
    wrong = attempt("admin@a.test", "incorrecta-123")
    ghost = attempt("nadie@a.test", "incorrecta-123")
    assert locked == wrong == ghost and locked[0] == 401
    assert (
        "retry-after"
        not in client.post(f"{API}/auth/login", json={"email": "ventas@a.test", "password": PASSWORD}).headers
    )


def test_s5_login_bloqueado_ejecuta_la_verificacion_de_hash(
    client: Api, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from erp.modules.core import auth_service

    for _ in range(5):
        client.post(f"{API}/auth/login", json={"email": "ventas@a.test", "password": "incorrecta-123"})
    calls: list[str | None] = []
    real = auth_service.verify_password
    monkeypatch.setattr(auth_service, "verify_password", lambda h, p: calls.append(h) or real(h, p))
    client.post(f"{API}/auth/login", json={"email": "ventas@a.test", "password": PASSWORD})
    assert len(calls) == 1


def test_s5_alta_con_email_de_otra_empresa_no_revela_su_existencia(admin_api: Api, world: World) -> None:
    body = {
        "email": "admin@b.test",  # existe en B, no en A
        "name": "Nombre Inventado",
        "password": "Clave-inicial-segura-1",
        "assignments": [
            {"company_id": str(world.company_a), "role_ids": [str(world.roles_a["Ventas"].id)], "is_default": True}
        ],
    }
    r = admin_api.post(f"{API}/users", json=body)
    # misma respuesta que un alta nueva; se anade la membresia, no se toca la clave ni el nombre
    assert r.status_code == 201 and r.json()["name"] == "Nombre Inventado"
    admin_b = make_api(admin_api.app)
    admin_b.login("admin@b.test")  # su clave sigue siendo la de siempre
    assert admin_b.get(f"{API}/auth/me").json()["user"]["name"] == "Admin B"
    # ya es miembro de A: ahora si es un duplicado visible (lo veria en el listado)
    assert admin_api.post(f"{API}/users", json=body).status_code == 409
