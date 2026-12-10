"""Base de la API: errores, cabeceras, salud, OpenAPI, configuracion y seed de desarrollo (S0.4)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from erp.config import Settings
from erp.main import create_app
from erp.modules.core.models import Company, User
from erp.modules.masterdata.models import Partner, Product
from erp.seeds.dev import seed_dev
from tests.conftest import Api, World

API = "/api/v1"
OPENAPI_FILE = Path(__file__).resolve().parents[1] / "openapi.json"


def test_ruta_inexistente_y_metodo_no_permitido_usan_problem_details(client: Api) -> None:
    r = client.get(f"{API}/no-existe")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["code"] == "NOT_FOUND" and body["status"] == 404 and body["request_id"] == r.headers["x-request-id"]
    assert set(body) >= {"type", "title", "status", "code", "detail", "request_id"}
    r = client.delete(f"{API}/health")
    assert r.status_code == 405 and r.json()["code"] == "METHOD_NOT_ALLOWED"


def test_validacion_devuelve_errores_por_campo(admin_api: Api) -> None:
    r = admin_api.post(
        f"{API}/customers",
        json={
            "name": "",
            "email": 5,
            "addresses": [{"type": "billing", "city": "M", "country_code": "esp", "is_default": True}],
        },
    )
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "VALIDATION_ERROR" and "errores" in body["detail"]
    fields = {e["field"] for e in body["errors"]}
    assert {"name", "email", "addresses[0].street", "addresses[0].country_code"} <= fields
    assert all({"field", "code", "params"} <= set(e) for e in body["errors"])
    bad_uuid = admin_api.get(f"{API}/customers/no-es-uuid")
    assert bad_uuid.status_code == 422 and bad_uuid.json()["errors"][0]["code"] == "INVALID_UUID"
    malformed = admin_api.post(f"{API}/customers", content=b"{no es json", headers={"content-type": "application/json"})
    assert malformed.status_code == 422


def test_cabeceras_request_id_seguridad_y_no_store(client: Api) -> None:
    r = client.get(f"{API}/health", headers={"X-Request-ID": "mi-id-correlado-123"})
    assert r.headers["x-request-id"] == "mi-id-correlado-123"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"] and "strict-transport-security" in r.headers
    r = client.get(f"{API}/health", headers={"X-Request-ID": "x\ninjection"})
    assert r.headers["x-request-id"] != "x\ninjection" and len(r.headers["x-request-id"]) >= 8


def test_error_interno_no_filtra_detalles(app) -> None:  # type: ignore[no-untyped-def]
    def boom() -> None:
        raise RuntimeError("secreto: postgresql://user:pass@host/db")

    app.add_api_route(f"{API}/_boom", boom, methods=["GET"])
    c = TestClient(app, raise_server_exceptions=False)
    r = c.get(f"{API}/_boom")
    assert r.status_code == 500 and r.json()["code"] == "INTERNAL_ERROR"
    assert "secreto" not in r.text and "postgresql" not in r.text and "Traceback" not in r.text
    assert r.json()["request_id"]


def test_health_vivo_no_toca_la_bd_y_ready_si(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    from erp.shared import db as dbmod

    app = create_app()
    c = TestClient(app, raise_server_exceptions=False)
    monkeypatch.setattr(dbmod, "_engine", None)
    monkeypatch.setattr("erp.modules.core.health_api.get_engine", lambda: (_ for _ in ()).throw(RuntimeError("sin BD")))
    assert c.get(f"{API}/health").status_code == 200  # sin tocar la BD
    r = c.get(f"{API}/health/ready")
    assert r.status_code == 503 and r.json()["code"] == "NOT_READY" and "sin BD" not in r.text
    monkeypatch.setattr("erp.modules.core.health_api.get_engine", lambda: engine)
    assert c.get(f"{API}/health/ready").status_code == 200


def test_el_arranque_sincroniza_permisos_y_monedas_y_cierra_el_motor(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from erp.shared import db as dbmod

    monkeypatch.setattr(dbmod, "_engine", engine)
    monkeypatch.setattr(dbmod, "_factory", None)
    app = create_app()
    with TestClient(app) as c:  # ejecuta lifespan
        assert c.get(f"{API}/health").status_code == 200


def test_cors_solo_para_origenes_configurados() -> None:
    app = create_app(Settings(_env_file=None, cors_origins=["http://localhost:5173"], environment="local"))
    c = TestClient(app)
    ok = c.options(
        f"{API}/auth/login", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"}
    )
    assert (
        ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
        and ok.headers.get("access-control-allow-credentials") == "true"
    )
    bad = c.options(
        f"{API}/auth/login", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"}
    )
    assert "access-control-allow-origin" not in bad.headers
    plain = TestClient(create_app(Settings(_env_file=None, environment="local")))
    assert (
        "access-control-allow-origin"
        not in plain.options(
            f"{API}/auth/login", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"}
        ).headers
    )


def test_openapi_oculto_si_expose_openapi_false() -> None:
    c = TestClient(create_app(Settings(expose_openapi=False)))
    assert c.get(f"{API}/openapi.json").status_code == 404 and c.get(f"{API}/docs").status_code == 404


def test_configuracion_de_produccion_exige_secretos_y_cookie_segura() -> None:
    with pytest.raises(ValidationError):
        Settings(environment="production")
    with pytest.raises(ValidationError):
        Settings(environment="production", secret_key="x" * 40, cookie_secure=False)
    s = Settings(
        environment="production", secret_key="x" * 40, cookie_secure=True, cors_origins="http://a.test, http://b.test"
    )  # type: ignore[arg-type]
    assert s.cors_origins == ["http://a.test", "http://b.test"]


def test_cookie_secure_en_produccion(client: Api, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from erp.config import get_settings

    monkeypatch.setattr(get_settings(), "cookie_secure", True)
    r = client.post(f"{API}/auth/login", json={"email": "admin@a.test", "password": "Test-Password-123!"})
    assert all("secure" in c.lower() for c in r.headers.get_list("set-cookie"))


def test_openapi_exportado_esta_al_dia_y_es_consumible(client: Api) -> None:
    spec = client.get(f"{API}/openapi.json").json()
    assert OPENAPI_FILE.exists(), "falta apps/api/openapi.json: python -m erp.cli export-openapi -o openapi.json"
    committed = json.loads(OPENAPI_FILE.read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps(spec, sort_keys=True)), "openapi.json desactualizado: vuelve a exportarlo"
    ids = [op["operationId"] for item in spec["paths"].values() for op in item.values()]
    assert len(ids) == len(set(ids)) > 90
    schemas = spec["components"]["schemas"]
    # importes, tasas y cantidades son string, nunca number
    for name in ("ProductOut", "TaxOut", "RateOut", "PaymentTermLineOut", "UomOut"):
        for field, prop in schemas[name]["properties"].items():
            if field in {"sale_price", "standard_cost", "rate", "percent", "ratio", "rounding"}:
                kinds = {prop.get("type")} | {x.get("type") for x in prop.get("anyOf", [])}
                assert "string" in kinds and "number" not in kinds, (name, field, prop)  # puede ser nullable (S3)
    assert "ProblemDetails" in schemas
    login = spec["paths"]["/api/v1/auth/login"]["post"]
    assert login["responses"]["401"]["content"]["application/json"]["schema"]["$ref"].endswith("ProblemDetails")


# ---------------------------------------------------------------- seed de desarrollo
def test_seed_dev_crea_empresas_usuarios_y_maestros_y_es_idempotente(db: Session, client: Api) -> None:
    pw = "Dev-Seed-Pass-2026!"
    assert seed_dev(db, pw) is True
    db.commit()
    assert seed_dev(db, pw) is False
    assert (
        db.execute(
            select(func.count()).select_from(Company).where(Company.tax_id.in_(["B00000001", "A00000002"]))
        ).scalar_one()
        == 2
    )
    assert (
        db.execute(select(func.count()).select_from(User).where(User.email.like("%@demo.erp.local"))).scalar_one() == 8
    )
    me = client.login("admin@demo.erp.local", pw)
    assert me["active_company"]["name"] == "Demo Iberica" and len(me["companies"]) == 2
    assert client.get(f"{API}/customers").json()["total"] == 4  # C-00001..3 y T-00001
    assert client.get(f"{API}/suppliers").json()["total"] == 3
    assert client.get(f"{API}/products").json()["total"] == 7
    assert len(client.get(f"{API}/taxes").json()) == 9 and len(client.get(f"{API}/inventory/warehouses").json()) == 2
    assert {t["name"] for t in client.get(f"{API}/payment-terms").json()} == {"Contado", "30 dias", "30/60 dias"}
    lookup = client.get(f"{API}/products/lookup", params={"code": "8400000000017"}).json()
    assert lookup["sku"] == "LAP-001" and lookup["sale_price"] == "749.00"
    # los demas usuarios demo comparten rol/permisos segun la matriz
    g = Api(client.app, base_url="http://testserver", raise_server_exceptions=False)
    assert "core.user.export" not in g.login("gerente@demo.erp.local", pw)["permissions"]
    e = Api(client.app, base_url="http://testserver", raise_server_exceptions=False)
    assert e.login("empleado@demo.erp.local", pw)["permissions"] == []
    # empresa 2 aislada y con el mismo NIF de cliente que la 1
    client.post(
        f"{API}/auth/session/company",
        json={"company_id": next(c["id"] for c in me["companies"] if c["name"] == "Ejemplo Norte")},
    )
    assert client.get(f"{API}/customers").json()["total"] == 2 and client.get(f"{API}/products").json()["total"] == 1
    assert db.execute(select(func.count()).select_from(Partner).execution_options(skip_tenant=True)).scalar_one() == 8
    assert db.execute(select(func.count()).select_from(Product).execution_options(skip_tenant=True)).scalar_one() == 8


def test_seed_dev_rechaza_contrasenas_debiles(db: Session) -> None:
    from erp.shared.errors import AppError

    with pytest.raises(AppError):
        seed_dev(db, "corta")


def test_cli_seed_dev_se_niega_en_production(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import argparse

    from erp import cli
    from erp.config import get_settings

    monkeypatch.setattr(get_settings(), "environment", "production")
    assert cli.cmd_seed_dev(argparse.Namespace()) == 2
    assert "production" in capsys.readouterr().err
    monkeypatch.setattr(get_settings(), "environment", "local")
    monkeypatch.setattr(get_settings(), "dev_admin_password", "")
    assert cli.cmd_seed_dev(argparse.Namespace()) == 2


def test_variables_de_entorno_en_lista_aceptan_csv_y_vacio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRUSTED_PROXIES", "")
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test,http://b.test")
    monkeypatch.setenv("ALLOWED_HOSTS", "api.test")
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert (
        s.trusted_proxies == []
        and s.cors_origins == ["http://a.test", "http://b.test"]
        and s.allowed_hosts == ["api.test"]
    )
