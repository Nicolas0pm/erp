"""Empresa, ajustes, ejercicios, series y alta de empresa (RF-NUC-004/006/007)."""

import base64

from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core.models import AuditLog
from tests.conftest import Api, World

API = "/api/v1"
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def test_empresa_actual_y_edicion(admin_api: Api, world: World) -> None:
    c = admin_api.get(f"{API}/companies/current").json()
    assert c["legal_name"] == "Empresa A S.L." and c["base_currency"] == "EUR" and c["logo_url"] is None
    up = admin_api.patch(
        f"{API}/companies/current",
        json={
            "version": c["version"],
            "trade_name": "Empresa A",
            "address": {"street": "Calle 1", "city": "Madrid", "country_code": "ES"},
        },
    )
    assert up.status_code == 200 and up.json()["address"]["city"] == "Madrid" and up.json()["version"] == 2
    assert (
        admin_api.patch(f"{API}/companies/current", json={"version": 1, "trade_name": "x"}).json()["code"]
        == "VERSION_CONFLICT"
    )
    bad = admin_api.patch(f"{API}/companies/current", json={"version": 2, "base_currency": "ZZZ"})
    assert bad.status_code == 422 and bad.json()["errors"][0]["code"] == "UNKNOWN_CURRENCY"
    ok = admin_api.patch(f"{API}/companies/current", json={"version": 2, "base_currency": "USD"})
    assert ok.status_code == 200 and ok.json()["base_currency"] == "USD"  # sin documentos aun se puede cambiar


def test_solo_admin_edita_la_empresa(client: Api, world: World) -> None:
    client.login("ventas@a.test")
    assert client.get(f"{API}/companies/current").status_code == 200
    assert client.patch(f"{API}/companies/current", json={"version": 1, "trade_name": "x"}).status_code == 403
    assert client.get(f"{API}/fiscal-years").status_code == 403


def test_ajustes_formato_sesion_y_version(admin_api: Api) -> None:
    s = admin_api.get(f"{API}/companies/current/settings").json()
    assert s["locale"] == "es-ES" and s["timezone"] == "Europe/Madrid" and s["session_idle_minutes"] == 30
    assert s["tax_id_uniqueness"] == "warn" and s["default_prices_include_tax"] is False
    up = admin_api.patch(
        f"{API}/companies/current/settings",
        json={
            "version": s["version"],
            "session_idle_minutes": 45,
            "timezone": "Europe/Lisbon",
            "tax_rounding": "line",
            "default_prices_include_tax": True,
        },
    )
    assert up.status_code == 200
    out = up.json()
    assert out["session_idle_minutes"] == 45 and out["timezone"] == "Europe/Lisbon" and out["tax_rounding"] == "line"
    assert admin_api.patch(
        f"{API}/companies/current/settings", json={"version": 1, "tax_rounding": "line"}
    ).status_code in (200, 409)
    assert (
        admin_api.patch(
            f"{API}/companies/current/settings", json={"version": out["version"], "session_idle_minutes": 1}
        ).status_code
        == 422
    )
    assert (
        admin_api.patch(
            f"{API}/companies/current/settings", json={"version": out["version"], "tax_id_uniqueness": "nunca"}
        ).status_code
        == 422
    )
    # la caducidad por inactividad usa el ajuste de la empresa
    me = admin_api.get(f"{API}/auth/me").json()
    assert me["session"]["idle_timeout_minutes"] == 45


def test_ajustes_con_referencias_inexistentes(admin_api: Api) -> None:
    s = admin_api.get(f"{API}/companies/current/settings").json()
    r = admin_api.patch(
        f"{API}/companies/current/settings",
        json={"version": s["version"], "default_warehouse_id": "8d4b1d2e-0000-4000-8000-000000000000"},
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "INVALID_REFERENCE"
    wh = admin_api.post(f"{API}/inventory/warehouses", json={"code": "CEN", "name": "Central"}).json()
    ok = admin_api.patch(
        f"{API}/companies/current/settings", json={"version": s["version"], "default_warehouse_id": wh["id"]}
    )
    assert ok.status_code == 200 and ok.json()["default_warehouse_id"] == wh["id"]


def test_logo_subida_validacion_y_descarga(admin_api: Api) -> None:
    ok = admin_api.put(f"{API}/companies/current/logo", files={"file": ("logo.png", PNG, "image/png")})
    assert ok.status_code == 200 and ok.json()["logo_url"] == "/api/v1/companies/current/logo"
    got = admin_api.get(f"{API}/companies/current/logo")
    assert got.status_code == 200 and got.content == PNG and got.headers["content-type"] == "image/png"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert admin_api.get(f"{API}/auth/me").json()["active_company"]["logo_url"]
    # el tipo se decide por los bytes, no por la cabecera ni la extension
    fake = admin_api.put(
        f"{API}/companies/current/logo", files={"file": ("logo.png", b"MZ\x90\x00 no es imagen", "image/png")}
    )
    assert fake.status_code == 422 and fake.json()["errors"][0]["code"] == "UNSUPPORTED_FILE_TYPE"
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert (
        admin_api.put(f"{API}/companies/current/logo", files={"file": ("l.svg", svg, "image/svg+xml")}).status_code
        == 422
    )
    clean = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"><rect width="1" height="1"/></svg>'
    # SVG ya no se admite ni limpio (S6)
    assert (
        admin_api.put(f"{API}/companies/current/logo", files={"file": ("l.svg", clean, "image/svg+xml")}).status_code
        == 422
    )
    big = PNG + b"0" * (512 * 1024)
    r = admin_api.put(f"{API}/companies/current/logo", files={"file": ("big.png", big, "image/png")})
    assert r.status_code == 413 and r.json()["code"] == "PAYLOAD_TOO_LARGE"


def test_ejercicios_fiscales(admin_api: Api) -> None:
    years = admin_api.get(f"{API}/fiscal-years").json()
    assert len(years) == 1 and years[0]["status"] == "open"
    cur = years[0]
    over = admin_api.post(
        f"{API}/fiscal-years", json={"code": "SOLAPE", "start_date": cur["start_date"], "end_date": cur["end_date"]}
    )
    assert over.status_code == 409 and over.json()["code"] == "OVERLAPPING_FISCAL_YEAR"
    ok = admin_api.post(
        f"{API}/fiscal-years", json={"code": "2100", "start_date": "2100-01-01", "end_date": "2100-12-31"}
    )
    assert ok.status_code == 201 and ok.json()["status"] == "open"
    dup = admin_api.post(
        f"{API}/fiscal-years", json={"code": "2100", "start_date": "2101-01-01", "end_date": "2101-12-31"}
    )
    assert dup.status_code == 409 and dup.json()["code"] == "DUPLICATE"
    rev = admin_api.post(
        f"{API}/fiscal-years", json={"code": "X", "start_date": "2102-12-31", "end_date": "2102-01-01"}
    )
    assert rev.status_code == 422


def test_series_de_numeracion(admin_api: Api) -> None:
    series = admin_api.get(f"{API}/document-series").json()
    assert len(series) == 11 and all(s["is_default"] for s in series)
    inv = admin_api.get(f"{API}/document-series", params={"document_type": "sales_invoice"}).json()
    assert len(inv) == 1 and inv[0]["prefix"] == "FV" and inv[0]["next_numbers"][0]["next_number"] == 1
    new = admin_api.post(
        f"{API}/document-series",
        json={"document_type": "sales_invoice", "code": "FV2", "prefix": "FX", "padding": 5, "is_default": True},
    )
    assert new.status_code == 201 and new.json()["is_default"] is True
    now = admin_api.get(f"{API}/document-series", params={"document_type": "sales_invoice"}).json()
    assert [s["code"] for s in now if s["is_default"]] == ["FV2"]
    assert (
        admin_api.post(
            f"{API}/document-series", json={"document_type": "sales_invoice", "code": "FV2", "prefix": "FX"}
        ).json()["code"]
        == "DUPLICATE"
    )
    assert (
        admin_api.post(
            f"{API}/document-series", json={"document_type": "sales_invoice", "code": "F3", "prefix": "fx!"}
        ).status_code
        == 422
    )
    assert (
        admin_api.post(
            f"{API}/document-series", json={"document_type": "raro", "code": "F3", "prefix": "FX"}
        ).status_code
        == 422
    )
    up = admin_api.patch(
        f"{API}/document-series/{new.json()['id']}", json={"version": new.json()["version"], "padding": 6}
    )
    assert up.status_code == 200 and up.json()["padding"] == 6


def test_serie_en_uso_no_cambia_prefijo(admin_api: Api, db: Session, world: World) -> None:
    from datetime import date

    from erp.shared.context import RequestContext, set_ctx
    from erp.shared.numbering import next_document_number

    inv = admin_api.get(f"{API}/document-series", params={"document_type": "sales_invoice"}).json()[0]
    set_ctx(db, RequestContext(company_id=world.company_a, user_id=world.admin.id))
    next_document_number(db, "sales_invoice", date.today())
    db.commit()
    r = admin_api.patch(f"{API}/document-series/{inv['id']}", json={"version": inv["version"], "prefix": "ZZ"})
    assert r.status_code == 409 and r.json()["code"] == "SERIES_IN_USE"
    assert (
        admin_api.patch(
            f"{API}/document-series/{inv['id']}", json={"version": inv["version"], "is_active": True}
        ).status_code
        == 200
    )
    shown = admin_api.get(f"{API}/document-series", params={"document_type": "sales_invoice"}).json()[0]
    assert shown["next_numbers"][0]["next_number"] == 2


def test_crear_empresa_setup(admin_api: Api, world: World, client: Api) -> None:
    r = admin_api.post(f"{API}/companies", json={"legal_name": "Nueva S.L.", "tax_id": "N-1", "base_currency": "EUR"})
    assert r.status_code == 201 and r.json()["legal_name"] == "Nueva S.L."
    dup = admin_api.post(f"{API}/companies", json={"legal_name": "Otra", "tax_id": "N-1"})
    assert dup.status_code == 409 and dup.json()["code"] == "DUPLICATE"
    # el creador queda como Admin de la nueva empresa y puede cambiar a ella
    me = admin_api.get(f"{API}/auth/me").json()
    assert len(me["companies"]) == 3
    new_id = r.json()["id"]
    sw = admin_api.post(f"{API}/auth/session/company", json={"company_id": new_id})
    assert sw.status_code == 200 and "core.company.edit" in sw.json()["permissions"]
    assert len(admin_api.get(f"{API}/roles").json()) == 8 and len(admin_api.get(f"{API}/document-series").json()) == 11
    assert admin_api.get(f"{API}/customers").json()["total"] == 0  # aislada de A
    bad = admin_api.post(f"{API}/companies", json={"legal_name": "Mala", "tax_id": "M-1", "base_currency": "ZZZ"})
    assert bad.status_code == 422
    client.login("ventas@a.test")
    assert client.post(f"{API}/companies", json={"legal_name": "X", "tax_id": "X-1"}).status_code == 403


def test_auditoria_de_cambios_de_empresa(admin_api: Api, db: Session) -> None:
    admin_api.patch(f"{API}/companies/current", json={"version": 1, "trade_name": "Marca Nueva"})
    rows = (
        db.execute(select(AuditLog).where(AuditLog.entity_type == "company", AuditLog.action == "update"))
        .scalars()
        .all()
    )
    assert rows and rows[0].changes == {"trade_name": [None, "Marca Nueva"]}
