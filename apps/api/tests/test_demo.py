"""Modo demostracion: empresa "Vivero Los Andes" (seed), acceso de solo lectura sin credenciales y su aislamiento.

El seed (~1 min en PGlite) corre UNA vez por modulo sobre una conexion propia con una transaccion que se revierte al
final. Por eso este modulo NO usa las fixtures `conn`/`db`/`app`/`client` (el motor de tests tiene un unico slot).
"""

import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from erp.config import get_settings
from erp.main import create_app
from erp.modules.core.company_service import create_company
from erp.modules.core.demo import (
    DEMO_COMPANY_TAX_ID,
    DEMO_EMAIL,
    DEMO_ROLE_NAME,
    DEMO_SEED_EMAIL,
    demo_permission_codes,
)
from erp.modules.core.models import Company, Membership, Role, RolePermission, User
from erp.modules.core.schemas import CompanyCreate
from erp.seeds.demo import seed_demo
from erp.shared.clock import utcnow
from erp.shared.context import RequestContext, set_ctx
from erp.shared.db import get_db
from erp.shared.passwords import hash_password
from tests.conftest import PASSWORD, Api, make_api

API = "/api/v1"
DEMO_PREFIX = "DEMO_READ_ONLY"


@dataclass
class DemoWorld:
    conn: Connection
    app: FastAPI
    counts: dict[str, int]
    demo_company: uuid.UUID
    real_company: uuid.UUID
    real_customer: str


@pytest.fixture(scope="module")
def dw(engine: Engine) -> Iterator[DemoWorld]:
    conn = engine.connect()
    trans = conn.begin()
    counts = seed_demo(conn)
    assert counts is not None, "el seed debe crear la empresa en una BD de test limpia"

    app = create_app()

    def _get_db() -> Iterator[Session]:
        session = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
        try:
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
        finally:
            session.close()

    app.dependency_overrides[get_db] = _get_db

    # una empresa REAL con su administrador, para comprobar el aislamiento en ambos sentidos
    db = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
    set_ctx(db, RequestContext(system=True))
    admin = User(email="admin@real.test", name="Admin Real", password_hash=hash_password(PASSWORD))
    db.add(admin)
    db.flush()
    set_ctx(db, RequestContext(system=True, user_id=admin.id))
    real = create_company(db, CompanyCreate(legal_name="Empresa Real S.L.", tax_id="REAL-TAX-1"), admin.id)
    demo_id = db.execute(
        select(Company.id).where(Company.tax_id == DEMO_COMPANY_TAX_ID).execution_options(skip_tenant=True)
    ).scalar_one()
    db.commit()
    db.close()

    real_api = make_api(app)
    real_api.login("admin@real.test")
    r = real_api.post(f"{API}/customers", json={"name": "Cliente Real S.L.", "tax_id": "B-REAL-1"})
    assert r.status_code == 201, r.text
    yield DemoWorld(conn, app, counts, demo_id, real.id, r.json()["id"])
    trans.rollback()
    conn.close()


@pytest.fixture
def demo_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "demo_enabled", True)


@pytest.fixture
def demo_api(dw: DemoWorld, demo_on: None) -> Api:
    api = make_api(dw.app)
    r = api.post(f"{API}/auth/demo")
    assert r.status_code == 200, r.text
    api.headers["X-CSRF-Token"] = api.cookies.get("erp_csrf") or ""
    return api


@pytest.fixture
def real_api(dw: DemoWorld) -> Api:
    api = make_api(dw.app)
    api.login("admin@real.test")
    return api


def _session(dw: DemoWorld) -> Session:
    return Session(bind=dw.conn, join_transaction_mode="create_savepoint", expire_on_commit=False)


# ------------------------------------------------------------------ seed
def test_seed_genera_datos_coherentes(dw: DemoWorld, demo_api: Api) -> None:
    c = dw.counts
    assert c["productos"] >= 40 and c["clientes"] == 12 and c["proveedores"] == 6 and c["almacenes"] == 2
    assert c["ordenes_compra"] >= 20 and c["facturas_venta"] >= 40 and c["cobros"] >= 20 and c["rectificativas"] == 1
    s = _session(dw)
    for view in ("v_stock_integrity", "v_cost_integrity", "v_reservation_integrity"):
        assert s.execute(text(f"select count(*) from {view}")).scalar_one() == 0, view
    # la auditoria no se retrofecha: la particion de seguridad debe seguir vacia (checks.sql 6.2)
    assert s.execute(text("select count(*) from audit_log_default")).scalar_one() == 0
    # empresa en COP, ejercicio vigente y series con numeros emitidos
    company = demo_api.get(f"{API}/companies/current").json()
    assert company["base_currency"] == "COP" and company["legal_name"] == "Vivero Los Andes S.A.S."
    assert company["address"]["country_code"] == "CO"
    # historial repartido en varios meses, con facturas vencidas, parciales y cobradas y una rectificativa
    inv = demo_api.get(f"{API}/sales/invoices?page_size=100").json()["items"]
    months = {i["date"][:7] for i in inv}
    assert len(months) >= 5
    assert {"paid", "overdue", "partial", "pending"} <= {i["payment_status"] for i in inv}
    assert any(i["number"].startswith("FR-") for i in inv)  # rectificativa (serie propia)
    assert min(i["date"] for i in inv) < (utcnow().date() - timedelta(days=120)).isoformat()
    # presupuestos en todos los estados, pedidos con reservas, albaranes y recepciones parciales
    quotes = demo_api.get(f"{API}/sales/quotes?page_size=100").json()["items"]
    assert {"accepted", "expired", "rejected", "sent", "draft"} <= {
        q.get("effective_status") or q["status"] for q in quotes
    }
    orders = demo_api.get(f"{API}/sales/orders?page_size=100").json()["items"]
    assert {"partial", "pending", "delivered"} <= {o["delivery_status"] for o in orders}
    po = demo_api.get(f"{API}/purchases/orders?page_size=100").json()["items"]
    assert {"received", "received_partial", "confirmed", "draft"} <= {o["status"] for o in po}
    sinv = demo_api.get(f"{API}/purchases/invoices?page_size=100").json()["items"]
    assert any(i["payment_status"] == "paid" for i in sinv) and any(i["payment_status"] != "paid" for i in sinv)
    # stock: algun producto agotado, alguno bajo y reservas vivas
    rows = demo_api.get(f"{API}/inventory/stock?page_size=100").json()["items"]
    by_sku: dict[str, float] = {}
    for r in rows:
        by_sku[r["product"]["sku"]] = by_sku.get(r["product"]["sku"], 0) + float(r["on_hand"])
    assert by_sku["ORQ-003"] == 0 and 0 < by_sku["FRU-003"] <= 5
    assert any(float(r["reserved"]) > 0 for r in rows) and any(float(r["incoming"]) > 0 for r in rows)
    # el dashboard tiene curva (mes actual y anterior)
    kpis = {k["key"]: k for k in demo_api.get(f"{API}/dashboard").json()["kpis"]}
    assert float(kpis["sales_month"]["value"]) > 0 and float(kpis["sales_month"]["previous_value"]) > 0
    assert float(kpis["overdue_receivables"]["value"]) > 0


def test_seed_es_idempotente(dw: DemoWorld) -> None:
    s = _session(dw)
    before = s.execute(
        text("select (select count(*) from sales_invoices), (select count(*) from companies where tax_id = :t)"),
        {"t": DEMO_COMPANY_TAX_ID},
    ).one()
    assert seed_demo(dw.conn) is None  # ya existe: no hace nada
    after = s.execute(
        text("select (select count(*) from sales_invoices), (select count(*) from companies where tax_id = :t)"),
        {"t": DEMO_COMPANY_TAX_ID},
    ).one()
    assert tuple(before) == tuple(after) and after[1] == 1


def test_seed_resincroniza_el_rol_demo(dw: DemoWorld) -> None:
    s = _session(dw)
    role = s.execute(
        select(Role)
        .where(Role.company_id == dw.demo_company, Role.name == DEMO_ROLE_NAME)
        .execution_options(skip_tenant=True)
    ).scalar_one()
    set_ctx(s, RequestContext(system=True, company_id=dw.demo_company))
    s.add(RolePermission(company_id=dw.demo_company, role_id=role.id, permission_code="sales.order.create"))
    s.commit()
    assert seed_demo(dw.conn) is None
    codes = set(
        s.execute(
            select(RolePermission.permission_code)
            .where(RolePermission.role_id == role.id)
            .execution_options(skip_tenant=True)
        ).scalars()
    )
    assert codes == set(demo_permission_codes())


def test_permisos_demo_son_solo_lectura() -> None:
    codes = demo_permission_codes()
    assert codes and all(c.rsplit(".", 1)[1] in {"view", "export", "view_cost"} for c in codes)
    assert not [c for c in codes if c.startswith(("core.user", "core.role", "core.audit"))]
    assert (
        "masterdata.product.view_cost" in codes
        and "reporting.dashboard.view" in codes
        and "sales.invoice.export" in codes
    )


def test_aislamiento_empresas_y_miembros(dw: DemoWorld) -> None:
    s = _session(dw)
    demo_user = s.execute(select(User).where(User.email == DEMO_EMAIL).execution_options(skip_tenant=True)).scalar_one()
    assert demo_user.password_hash == "!" and demo_user.is_active
    mems = (
        s.execute(
            select(Membership.company_id).where(Membership.user_id == demo_user.id).execution_options(skip_tenant=True)
        )
        .scalars()
        .all()
    )
    assert mems == [dw.demo_company]  # el demo NO es miembro de ninguna otra empresa
    real_mems = (
        s.execute(
            select(Membership.company_id)
            .join(User, User.id == Membership.user_id)
            .where(User.email == "admin@real.test")
            .execution_options(skip_tenant=True)
        )
        .scalars()
        .all()
    )
    assert real_mems == [dw.real_company]  # el admin real no es miembro de la demo
    op = s.execute(select(User).where(User.email == DEMO_SEED_EMAIL).execution_options(skip_tenant=True)).scalar_one()
    assert not op.is_active  # el operador de carga queda dado de baja
    n_members = s.execute(
        select(func.count())
        .select_from(Membership)
        .where(Membership.company_id == dw.demo_company)
        .execution_options(skip_tenant=True)
    ).scalar_one()
    assert n_members == 4  # operador, 2 vendedores ficticios y demo


def test_demo_no_ve_la_otra_empresa_ni_cambia_de_empresa(dw: DemoWorld, demo_api: Api) -> None:
    names = [c["name"] for c in demo_api.get(f"{API}/customers?page_size=100").json()["items"]]
    assert "Cliente Real S.L." not in names and len(names) == 12
    assert demo_api.get(f"{API}/customers/{dw.real_customer}").status_code == 404
    r = demo_api.post(f"{API}/auth/session/company", json={"company_id": str(dw.real_company)})
    assert r.status_code == 403 and r.json()["code"] == DEMO_PREFIX
    me = demo_api.get(f"{API}/auth/me").json()
    assert [c["id"] for c in me["companies"]] == [str(dw.demo_company)]


def test_admin_real_no_ve_la_demo(dw: DemoWorld, real_api: Api, demo_api: Api) -> None:
    me = real_api.get(f"{API}/auth/me").json()
    assert me["is_demo"] is False and [c["id"] for c in me["companies"]] == [str(dw.real_company)]
    assert real_api.get(f"{API}/sales/invoices").json()["total"] == 0
    assert [c["name"] for c in real_api.get(f"{API}/customers").json()["items"]] == ["Cliente Real S.L."]
    demo_invoice = demo_api.get(f"{API}/sales/invoices?page_size=1").json()["items"][0]["id"]
    assert real_api.get(f"{API}/sales/invoices/{demo_invoice}").status_code == 404
    r = real_api.post(f"{API}/auth/session/company", json={"company_id": str(dw.demo_company)})
    assert r.status_code == 403 and r.json()["code"] == "COMPANY_NOT_ALLOWED"
    # el usuario demo no aparece en los listados de usuarios de la otra empresa
    emails = [u["email"] for u in real_api.get(f"{API}/users").json()["items"]]
    assert DEMO_EMAIL not in emails and "camila.torres@vivero.invalid" not in emails


def test_admin_real_no_puede_crear_ni_asignar_al_usuario_demo(dw: DemoWorld, real_api: Api) -> None:
    body = {
        "email": DEMO_EMAIL,
        "name": "Intruso",
        "assignments": [{"company_id": str(dw.real_company), "role_ids": [], "is_default": True}],
    }
    r = real_api.post(f"{API}/users", json=body)
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"
    me = real_api.get(f"{API}/auth/me").json()
    uid = me["user"]["id"]
    r = real_api.patch(f"{API}/users/{uid}", json={"version": 1, "email": DEMO_EMAIL})
    assert r.status_code == 409


# ------------------------------------------------------------------ /auth/demo
def test_auth_demo_deshabilitado_devuelve_404(dw: DemoWorld, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "demo_enabled", False)
    api = make_api(dw.app)
    r = api.post(f"{API}/auth/demo")
    assert r.status_code == 404 and "erp_session" not in api.cookies


def test_auth_demo_crea_sesion_de_solo_lectura(dw: DemoWorld, demo_on: None) -> None:
    api = make_api(dw.app)
    r = api.post(f"{API}/auth/demo")  # sin cuerpo, sin credenciales, sin CSRF previo
    assert r.status_code == 200, r.text
    assert api.cookies.get("erp_session") and api.cookies.get("erp_csrf")
    me = r.json()
    assert me["is_demo"] is True and me["user"]["email"] == DEMO_EMAIL
    assert me["active_company"]["name"] == "Vivero Los Andes S.A.S." and me["active_company"]["base_currency"] == "COP"
    perms = set(me["permissions"])
    assert perms == set(demo_permission_codes())
    assert not [
        p
        for p in perms
        if p.rsplit(".", 1)[1] in {"create", "edit", "approve", "cancel", "create_inbound", "create_outbound"}
    ]
    assert api.get(f"{API}/auth/me").json()["is_demo"] is True
    # caducidad absoluta corta (2 h por defecto)
    from datetime import datetime

    left = datetime.fromisoformat(me["session"]["expires_at"].replace("Z", "+00:00")) - utcnow()
    assert timedelta(hours=1, minutes=55) < left <= timedelta(hours=2)


def test_demo_puede_leer_exportar_y_ver_costes(demo_api: Api) -> None:
    for path in (
        "/dashboard",
        "/products?page_size=5",
        "/inventory/stock?page_size=5",
        "/treasury/payments?page_size=5",
        "/reports/receivables-aging",
        "/fiscal-years",
    ):
        r = demo_api.get(f"{API}{path}")
        assert r.status_code == 200, (path, r.text)
    prod = demo_api.get(f"{API}/products?q=INT-001").json()["items"][0]
    assert demo_api.get(f"{API}/products/{prod['id']}").json()["standard_cost"] is not None  # ve costes
    inv = demo_api.get(f"{API}/sales/invoices?page_size=1").json()["items"][0]
    assert demo_api.get(f"{API}/sales/invoices/{inv['id']}/pdf").status_code == 200
    assert demo_api.get(f"{API}/sales/invoices/export").status_code == 200
    # datos sensibles: usuarios, roles y auditoria quedan fuera
    for path in ("/users", "/roles", "/audit-logs"):
        assert demo_api.get(f"{API}{path}").status_code == 403


def test_auth_demo_responde_503_si_la_empresa_no_esta_lista(dw: DemoWorld, demo_on: None) -> None:
    sp = dw.conn.begin_nested()
    try:
        dw.conn.execute(text("update companies set is_active = false where tax_id = :t"), {"t": DEMO_COMPANY_TAX_ID})
        r = make_api(dw.app).post(f"{API}/auth/demo")
        assert r.status_code == 503 and r.json()["code"] == "DEMO_NOT_READY"
    finally:
        sp.rollback()


def test_auth_demo_tiene_rate_limit_por_ip(dw: DemoWorld, demo_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "demo_rate_limit_per_minute", 3)
    api = make_api(dw.app)
    assert [api.post(f"{API}/auth/demo").status_code for _ in range(3)] == [200, 200, 200]
    r = api.post(f"{API}/auth/demo")
    assert r.status_code == 429 and r.json()["code"] == "TOO_MANY_ATTEMPTS" and "retry-after" in r.headers


# ------------------------------------------------------------------ login normal y guard
def test_el_usuario_demo_no_puede_entrar_con_contrasena(dw: DemoWorld) -> None:
    api = make_api(dw.app)
    for pw in ("!", "x", PASSWORD, "demo", "a" * 64):
        r = api.post(f"{API}/auth/login", json={"email": DEMO_EMAIL, "password": pw})
        assert r.status_code == 401 and r.json()["code"] == "INVALID_CREDENTIALS", pw
    assert "erp_session" not in api.cookies
    # mayusculas y espacios tampoco abren la puerta
    r = api.post(f"{API}/auth/login", json={"email": f"  {DEMO_EMAIL.upper()} ", "password": PASSWORD})
    assert r.status_code == 401
    # ni se puede pedir un enlace de recuperacion para esa cuenta
    s = _session(dw)
    n0 = s.execute(text("select count(*) from password_reset_tokens")).scalar_one()
    assert api.post(f"{API}/auth/password/forgot", json={"email": DEMO_EMAIL}).status_code == 202
    assert s.execute(text("select count(*) from password_reset_tokens")).scalar_one() == n0


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/customers", {"name": "Hack"}),
        ("PATCH", "/customers/{id}", {"version": 1, "name": "Hack"}),
        ("DELETE", "/customers/{id}", None),
        ("POST", "/products", {"sku": "X"}),
        ("POST", "/sales/orders", {}),
        ("POST", "/sales/invoices/{id}/confirm", {"version": 1}),
        ("PATCH", "/sales/invoices/{id}", {"version": 1}),
        ("POST", "/purchases/orders", {}),
        ("POST", "/inventory/adjustments", {}),
        ("POST", "/treasury/payments", {}),
        ("PUT", "/companies/current/logo", None),
        ("PATCH", "/companies/current", {"version": 1}),
        ("POST", "/users", {}),
        ("POST", "/roles", {}),
        ("POST", "/auth/password/change", {"current_password": "a", "new_password": "b"}),
    ],
)
def test_guard_rechaza_escrituras_de_la_sesion_demo(
    demo_api: Api, method: str, path: str, body: dict[str, Any] | None
) -> None:
    path = path.replace("{id}", str(uuid.uuid4()))
    r = demo_api.request(method, f"{API}{path}", json=body)
    assert r.status_code == 403 and r.json()["code"] == DEMO_PREFIX, r.text


def test_guard_actua_aunque_el_rol_tuviera_el_permiso(dw: DemoWorld, demo_api: Api) -> None:
    s = _session(dw)
    role = s.execute(
        select(Role)
        .where(Role.company_id == dw.demo_company, Role.name == DEMO_ROLE_NAME)
        .execution_options(skip_tenant=True)
    ).scalar_one()
    set_ctx(s, RequestContext(system=True, company_id=dw.demo_company))
    extra = [
        "sales.order.create",
        "sales.invoice.approve",
        "masterdata.customer.create",
        "masterdata.customer.edit",
        "core.user.create",
    ]
    for code in extra:
        s.add(RolePermission(company_id=dw.demo_company, role_id=role.id, permission_code=code))
    s.commit()
    try:
        assert "sales.order.create" in demo_api.get(f"{API}/auth/me").json()["permissions"]  # el rol SI lo tiene ahora
        cust = demo_api.get(f"{API}/customers?page_size=1").json()["items"][0]
        for method, path, body in (
            ("POST", "/customers", {"name": "Nuevo", "tax_id": "Z1"}),
            ("PATCH", f"/customers/{cust['id']}", {"version": 1, "name": "Cambiado"}),
            ("POST", "/sales/orders", {"partner_id": cust["id"], "warehouse_id": str(uuid.uuid4()), "lines": []}),
            ("POST", "/users", {"email": "a@b.co", "name": "x", "assignments": []}),
        ):
            r = demo_api.request(method, f"{API}{path}", json=body)
            assert r.status_code == 403 and r.json()["code"] == DEMO_PREFIX, (method, path, r.text)
        assert demo_api.get(f"{API}/customers/{cust['id']}").json()["name"] == cust["name"]  # nada cambio
    finally:
        s.rollback()
        for code in extra:
            s.execute(
                text("delete from role_permissions where role_id = :r and permission_code = :c"),
                {"r": role.id, "c": code},
            )
        s.commit()


def test_guard_cubre_todas_las_rutas_de_escritura(dw: DemoWorld, demo_api: Api) -> None:
    """Ninguna ruta no segura (salvo las publicas y el cierre de sesion) escapa del guard de la sesion demo."""
    skip = ("/auth/logout", "/auth/login", "/auth/demo", "/auth/password/forgot", "/auth/password/reset")
    checked = 0
    for path, item in dw.app.openapi()["paths"].items():
        if path.endswith(skip):
            continue
        for method in item:
            if method.upper() in {"GET", "HEAD", "OPTIONS"}:
                continue
            url = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)
            r = demo_api.request(method.upper(), url, json={})
            assert r.status_code == 403 and r.json().get("code") == DEMO_PREFIX, (
                method,
                path,
                r.status_code,
                r.text[:120],
            )
            checked += 1
    assert checked > 60


def test_el_usuario_demo_puede_cerrar_sesion(demo_api: Api) -> None:
    assert demo_api.post(f"{API}/auth/logout").status_code == 204
    assert demo_api.get(f"{API}/auth/me").status_code == 401


def test_arranque_siembra_en_segundo_plano_sin_propagar_errores(monkeypatch: pytest.MonkeyPatch) -> None:
    from erp.seeds import demo as demo_mod

    calls: list[object] = []

    def fake_run(engine: object) -> None:
        calls.append(engine)
        raise RuntimeError("fallo simulado del seed")  # no debe tumbar el hilo ni la API

    monkeypatch.setattr(demo_mod, "run_seed_demo", fake_run)
    t = demo_mod.start_background_seed(delay=0)
    t.join(timeout=10)
    assert not t.is_alive() and len(calls) == 1
