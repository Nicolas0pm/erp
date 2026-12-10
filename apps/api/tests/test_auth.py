"""Autenticacion: login, bloqueo, caducidad, CSRF, recuperacion, contrasenas (S1.1, S1.2)."""

import logging
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from erp.modules.core.models import AuditLog, PasswordResetToken, User, UserSession
from erp.shared import clock
from erp.shared.clock import utcnow
from tests.conftest import PASSWORD, Api, World

API = "/api/v1"


def test_login_ok_devuelve_me_y_cookies(client: Api, world: World) -> None:
    r = client.post(f"{API}/auth/login", json={"email": "ADMIN@a.test", "password": PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["email"] == "admin@a.test"
    assert body["active_company"]["id"] == str(world.company_a)
    assert {c["id"] for c in body["companies"]} == {str(world.company_a), str(world.company_b)}
    assert "core.user.view" in body["permissions"]
    s = body["session"]
    assert s["idle_timeout_minutes"] == 30 and s["idle_expires_at"] < s["expires_at"]
    set_cookie = " ".join(r.headers.get_list("set-cookie")).lower()
    assert "erp_session=" in set_cookie and "httponly" in set_cookie and "samesite=lax" in set_cookie
    assert "path=/api" in set_cookie and "erp_csrf=" in set_cookie
    assert r.headers["cache-control"] == "no-store"


def test_el_token_de_sesion_no_se_guarda_en_claro(client: Api, world: World, db: Session) -> None:
    client.login("admin@a.test")
    token = client.cookies.get("erp_session")
    assert token
    rows = db.execute(select(UserSession.token_hash)).scalars().all()
    assert rows and all(bytes(h) != token.encode() and len(h) == 32 for h in rows)


@pytest.mark.parametrize("email,pw", [("admin@a.test", "mala-clave-123"), ("nadie@a.test", PASSWORD)])
def test_login_credenciales_invalidas(client: Api, world: World, email: str, pw: str) -> None:
    r = client.post(f"{API}/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "INVALID_CREDENTIALS"
    assert "erp_session" not in r.cookies


def test_login_validacion_422(client: Api, world: World) -> None:
    r = client.post(f"{API}/auth/login", json={"email": "x"})
    assert r.status_code == 422
    assert r.json()["code"] == "VALIDATION_ERROR"
    assert {e["field"] for e in r.json()["errors"]} == {"password"}


def test_bloqueo_tras_5_fallos_y_desbloqueo_por_admin(client: Api, world: World, db: Session) -> None:
    for _ in range(5):
        assert (
            client.post(f"{API}/auth/login", json={"email": "ventas@a.test", "password": "incorrecta-123"}).status_code
            == 401
        )
    # aun con la contrasena correcta responde 401 generico (S5: no se revela el bloqueo)
    r = client.post(f"{API}/auth/login", json={"email": "ventas@a.test", "password": PASSWORD})
    assert r.status_code == 401 and r.json()["code"] == "INVALID_CREDENTIALS"
    assert "retry-after" not in r.headers
    admin = Api(client.app, base_url="http://testserver", raise_server_exceptions=False)
    admin.login("admin@a.test")
    uid = db.execute(select(User.id).where(User.email == "ventas@a.test")).scalar_one()
    assert admin.post(f"{API}/users/{uid}/unlock").status_code == 204
    client.login("ventas@a.test")


def test_el_bloqueo_expira_y_login_correcto_pone_el_contador_a_cero(client: Api, world: World) -> None:
    for _ in range(5):
        client.post(f"{API}/auth/login", json={"email": "ventas@a.test", "password": "incorrecta-123"})
    base = utcnow()
    clock.set_clock(lambda: base + timedelta(minutes=16))
    client.login("ventas@a.test")


def test_login_fallido_deja_auditoria_con_ip_y_sin_contrasena(client: Api, world: World, db: Session) -> None:
    client.post(f"{API}/auth/login", json={"email": "ventas@a.test", "password": "secreto-que-no-debe-aparecer"})
    rows = db.execute(select(AuditLog).where(AuditLog.action == "login_failed")).scalars().all()
    assert rows and "secreto-que-no-debe-aparecer" not in str([r.changes for r in rows])


def test_me_sin_sesion_401(client: Api) -> None:
    r = client.get(f"{API}/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "NOT_AUTHENTICATED"


def test_logout_invalida_la_sesion(client: Api, world: World) -> None:
    client.login("admin@a.test")
    token = client.cookies.get("erp_session")
    assert client.post(f"{API}/auth/logout").status_code == 204
    client.cookies.set("erp_session", token or "", path="/api")
    r = client.get(f"{API}/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "SESSION_EXPIRED"


def test_csrf_obligatorio_en_metodos_que_mutan(client: Api, world: World) -> None:
    client.login("admin@a.test")
    del client.headers["X-CSRF-Token"]
    r = client.post(f"{API}/taxes", json={"name": "IVA 7%", "rate": "7", "scope": "sale"})
    assert r.status_code == 403 and r.json()["code"] == "CSRF_FAILED"
    r = client.post(
        f"{API}/taxes", json={"name": "IVA 7%", "rate": "7", "scope": "sale"}, headers={"X-CSRF-Token": "falso"}
    )
    assert r.status_code == 403 and r.json()["code"] == "CSRF_FAILED"
    # las lecturas no lo necesitan
    assert client.get(f"{API}/taxes").status_code == 200


def test_caducidad_por_inactividad_deslizante_y_absoluta(client: Api, world: World) -> None:
    t0 = utcnow()
    clock.set_clock(lambda: t0)
    client.login("admin@a.test")
    # 20 min despues: sigue viva y se renueva (last_seen se actualiza como maximo una vez por minuto)
    clock.set_clock(lambda: t0 + timedelta(minutes=20))
    me = client.get(f"{API}/auth/me").json()
    assert client.get(f"{API}/auth/me").status_code == 200
    # 45 min despues de la renovacion (>30 inactivo): caducada
    clock.set_clock(lambda: t0 + timedelta(minutes=20 + 31))
    r = client.get(f"{API}/auth/me")
    assert r.status_code == 401 and r.json()["code"] == "SESSION_EXPIRED"
    assert me["session"]["idle_expires_at"]

    # caducidad absoluta (12 h) aunque haya actividad continua
    clock.set_clock(lambda: t0)
    client.login("admin@a.test")
    now = t0
    for _ in range(30):
        now += timedelta(minutes=25)
        clock.set_clock(lambda n=now: n)
        r = client.get(f"{API}/auth/me")
        if r.status_code == 401:
            break
    assert r.status_code == 401 and now - t0 <= timedelta(hours=13)


def test_idle_expires_at_se_renueva_con_la_actividad(client: Api, world: World) -> None:
    t0 = utcnow()
    clock.set_clock(lambda: t0)
    first = client.login("admin@a.test")["session"]["idle_expires_at"]
    clock.set_clock(lambda: t0 + timedelta(minutes=5))
    second = client.get(f"{API}/auth/me").json()["session"]["idle_expires_at"]
    assert second > first


def test_desactivar_usuario_invalida_sus_sesiones(client: Api, world: World, db: Session) -> None:
    seller = Api(client.app, base_url="http://testserver", raise_server_exceptions=False)
    seller.login("ventas@a.test")
    client.login("admin@a.test")
    u = client.get(f"{API}/users", params={"q": "ventas"}).json()["items"][0]
    assert client.post(f"{API}/users/{u['id']}/deactivate", json={"version": u["version"]}).status_code == 200
    r = seller.get(f"{API}/auth/me")
    assert r.status_code == 401
    seller.login("ventas@a.test", expect=401)


def test_cambio_de_empresa_activa(client: Api, world: World) -> None:
    client.login("admin@a.test")
    r = client.post(f"{API}/auth/session/company", json={"company_id": str(world.company_b)})
    assert r.status_code == 200 and r.json()["active_company"]["id"] == str(world.company_b)
    # el filtro multiempresa pasa a B
    assert client.get(f"{API}/auth/me").json()["active_company"]["id"] == str(world.company_b)
    assert {u["email"] for u in client.get(f"{API}/users").json()["items"]} == {"admin@a.test", "admin@b.test"}


def test_cambio_a_empresa_ajena_403(client: Api, world: World) -> None:
    client.login("ventas@a.test")
    r = client.post(f"{API}/auth/session/company", json={"company_id": str(world.company_b)})
    assert r.status_code == 403 and r.json()["code"] == "COMPANY_NOT_ALLOWED"


def test_cambio_de_contrasena(client: Api, world: World) -> None:
    other = Api(client.app, base_url="http://testserver", raise_server_exceptions=False)
    other.login("ventas@a.test")
    client.login("ventas@a.test")
    bad = client.post(
        f"{API}/auth/password/change", json={"current_password": "no-es", "new_password": "Nueva-clave-segura-9"}
    )
    assert bad.status_code == 422 and bad.json()["errors"][0]["code"] == "WRONG_PASSWORD"
    weak = client.post(f"{API}/auth/password/change", json={"current_password": PASSWORD, "new_password": "corta"})
    assert weak.status_code == 422 and weak.json()["errors"][0]["code"] == "PASSWORD_TOO_WEAK"
    common = client.post(
        f"{API}/auth/password/change", json={"current_password": PASSWORD, "new_password": "password1234"}
    )
    assert common.status_code == 422 and common.json()["errors"][0]["code"] == "PASSWORD_TOO_WEAK"
    ok = client.post(
        f"{API}/auth/password/change", json={"current_password": PASSWORD, "new_password": "Nueva-clave-segura-9"}
    )
    assert ok.status_code == 204
    assert client.get(f"{API}/auth/me").status_code == 200  # la sesion actual sigue
    assert other.get(f"{API}/auth/me").status_code == 401  # las demas se invalidan
    client.login("ventas@a.test", password="Nueva-clave-segura-9")
    client.login("ventas@a.test", expect=401)


def _reset_token(db: Session, email: str) -> str:
    """Genera un token como lo hace el servicio y devuelve el valor en claro."""
    from erp.modules.core import auth_service

    user = db.execute(select(User).where(User.email == email)).scalar_one()
    token = auth_service.create_reset_token(db, user)
    db.commit()
    return token


def test_forgot_responde_202_siempre(client: Api, world: World, db: Session) -> None:
    assert client.post(f"{API}/auth/password/forgot", json={"email": "ventas@a.test"}).status_code == 202
    assert client.post(f"{API}/auth/password/forgot", json={"email": "no-existe@a.test"}).status_code == 202
    n = db.execute(select(PasswordResetToken)).scalars().all()
    assert len(n) == 1


def test_reset_de_contrasena_token_de_un_solo_uso(client: Api, world: World, db: Session) -> None:
    token = _reset_token(db, "ventas@a.test")
    r = client.post(f"{API}/auth/password/reset", json={"token": token, "new_password": "Otra-clave-muy-larga-1"})
    assert r.status_code == 204
    client.login("ventas@a.test", password="Otra-clave-muy-larga-1")
    again = client.post(f"{API}/auth/password/reset", json={"token": token, "new_password": "Otra-clave-muy-larga-2"})
    assert again.status_code == 400 and again.json()["code"] == "TOKEN_INVALID_OR_EXPIRED"


def test_reset_token_caducado_y_desconocido(client: Api, world: World, db: Session) -> None:
    token = _reset_token(db, "ventas@a.test")
    base = utcnow()
    clock.set_clock(lambda: base + timedelta(hours=1, minutes=1))
    r = client.post(f"{API}/auth/password/reset", json={"token": token, "new_password": "Otra-clave-muy-larga-1"})
    assert r.status_code == 400 and r.json()["code"] == "TOKEN_INVALID_OR_EXPIRED"
    r = client.post(f"{API}/auth/password/reset", json={"token": "x" * 40, "new_password": "Otra-clave-muy-larga-1"})
    assert r.status_code == 400


def test_reset_con_contrasena_debil_no_consume_el_token(client: Api, world: World, db: Session) -> None:
    token = _reset_token(db, "ventas@a.test")
    r = client.post(f"{API}/auth/password/reset", json={"token": token, "new_password": "corta"})
    assert r.status_code == 422
    ok = client.post(f"{API}/auth/password/reset", json={"token": token, "new_password": "Otra-clave-muy-larga-1"})
    assert ok.status_code == 204


def test_la_base_de_datos_solo_guarda_el_hash_del_token_de_reset(client: Api, world: World, db: Session) -> None:
    token = _reset_token(db, "ventas@a.test")
    stored = db.execute(select(PasswordResetToken.token_hash)).scalar_one()
    assert bytes(stored) != token.encode() and len(stored) == 32


def test_limitador_por_ip_en_login(client: Api, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from erp.config import get_settings

    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 3)
    codes = [
        client.post(f"{API}/auth/login", json={"email": "x@a.test", "password": "mala-clave-1234"}).status_code
        for _ in range(5)
    ]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]
    r = client.post(f"{API}/auth/login", json={"email": "x@a.test", "password": "mala-clave-1234"})
    assert r.json()["code"] == "TOO_MANY_ATTEMPTS" and "retry-after" in r.headers


def test_contrasenas_y_tokens_no_aparecen_en_los_logs(
    client: Api, world: World, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    secret = "Clave-ultra-secreta-77"
    with caplog.at_level(logging.DEBUG):
        client.post(f"{API}/auth/login", json={"email": "admin@a.test", "password": secret})
        client.login("admin@a.test")
        client.post(f"{API}/auth/password/change", json={"current_password": PASSWORD, "new_password": secret})
    out = capfd.readouterr()
    blob = out.out + out.err + caplog.text
    assert secret not in blob and PASSWORD not in blob
    assert (client.cookies.get("erp_session") or "x") not in blob


def test_auditoria_de_login_y_logout(client: Api, world: World, db: Session) -> None:
    client.login("admin@a.test")
    client.post(f"{API}/auth/logout")
    actions = {r.action for r in db.execute(select(AuditLog).where(AuditLog.entity_type == "user")).scalars()}
    assert {"login", "logout"} <= actions
    assert (
        db.execute(
            text(
                "select count(*) from audit_log where changes::text like '%password_hash%' and changes::text not like '%***%'"
            )
        ).scalar_one()
        == 0
    )


def test_forgot_con_smtp_envia_el_enlace_por_correo(client: Api, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from erp.config import get_settings

    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp.test")
    monkeypatch.setattr(
        "erp.modules.core.auth_api.send_mail", lambda to, subject, body: sent.append((to, subject, body)) or True
    )
    assert client.post(f"{API}/auth/password/forgot", json={"email": "ventas@a.test"}).status_code == 202
    assert client.post(f"{API}/auth/password/forgot", json={"email": "nadie@a.test"}).status_code == 202
    assert len(sent) == 1 and sent[0][0] == "ventas@a.test" and "/reset-password?token=" in sent[0][2]
    token = sent[0][2].split("token=")[1].split()[0]
    assert (
        client.post(
            f"{API}/auth/password/reset", json={"token": token, "new_password": "Recuperada-segura-1"}
        ).status_code
        == 204
    )


def test_admin_envia_el_restablecimiento_por_correo_si_hay_smtp(
    admin_api: Api, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from erp.config import get_settings

    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp.test")
    monkeypatch.setattr(
        "erp.modules.core.users_service.send_mail", lambda to, subject, body: sent.append((to, body)) or True
    )
    r = admin_api.post(f"{API}/users/{world.seller.id}/password-reset", json={"send_email": True})
    assert r.status_code == 200 and r.json()["reset_url"] is None  # la URL no se devuelve si se envia por correo
    assert len(sent) == 1 and sent[0][0] == "ventas@a.test" and "token=" in sent[0][1]


def test_estado_del_sistema_solo_para_quien_edita_la_empresa(admin_api: Api, client: Api, world: World) -> None:
    r = admin_api.get(f"{API}/admin/system-status")
    assert r.status_code == 200 and r.json()["db_limit_bytes"] == 1024**3
    other = Api(admin_api.app, base_url="http://testserver", raise_server_exceptions=False)
    other.login("ventas@a.test")
    assert other.get(f"{API}/admin/system-status").status_code == 403
