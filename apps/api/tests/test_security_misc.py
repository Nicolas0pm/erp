"""Auditoria de seguridad S3, S4, S6, S7, S8, S9."""

import contextlib

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core.models import User
from tests.conftest import Api, World, make_api
from tests.factories import Kit, user_with_role

API = "/api/v1"


# ------------------------------------------------------------------ S3
def test_s3_standard_cost_oculto_sin_view_cost(admin_api: Api, world: World, db: Session) -> None:
    kit = Kit(admin_api)
    r = admin_api.post(
        f"{API}/roles",
        json={
            "name": "Catalogo",
            "permission_codes": ["masterdata.product.view", "masterdata.product.create", "masterdata.product.edit"],
        },
    )
    assert r.status_code == 201
    user_with_role(db, world, "cat@a.test", "Ventas")
    uid = db.execute(select(User.id).where(User.email == "cat@a.test")).scalar_one()
    admin_api.put(
        f"{API}/users/{uid}/company-roles",
        json={"assignments": [{"company_id": str(world.company_a), "role_ids": [r.json()["id"]]}]},
    ).raise_for_status()
    cat = make_api(admin_api.app)
    cat.login("cat@a.test")
    body = {
        "sku": "S3-1",
        "name": "Secreto",
        "type": "storable",
        "uom_id": kit.uom["id"],
        "sale_price": "10",
        "standard_cost": "7.5",
    }
    created = cat.post(f"{API}/products", json=body)
    assert created.status_code == 201 and created.json()["standard_cost"] is None
    pid = created.json()["id"]
    assert cat.get(f"{API}/products/{pid}").json()["standard_cost"] is None
    upd = cat.patch(f"{API}/products/{pid}", json={"version": 1, "name": "Secreto 2"})
    assert upd.status_code == 200 and upd.json()["standard_cost"] is None
    # el admin (con view_cost) lo sigue viendo y el valor se guardo
    assert admin_api.get(f"{API}/products/{pid}").json()["standard_cost"] == "7.50"


# ------------------------------------------------------------------ S6
def _png(size: int = 8) -> bytes:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (size, size), (200, 10, 10)).save(buf, "PNG")
    return buf.getvalue()


def test_s6_logo_rechaza_archivos_que_solo_empiezan_como_imagen(admin_api: Api) -> None:
    good = _png()
    url = f"{API}/companies/current/logo"
    assert admin_api.put(url, files={"file": ("l.png", good, "image/png")}).status_code == 200
    got = admin_api.get(url)
    assert got.headers["content-disposition"].startswith("inline") and "logo.png" in got.headers["content-disposition"]
    # magic bytes validos + basura / truncado / carga ejecutable detras
    for bad in (
        good[:40],
        good[:-20],
        good + b"<script>alert(1)</script>",  # datos tras el final de la imagen
        b"\x89PNG\r\n\x1a\n" + b"<svg onload=1>",
    ):
        r = admin_api.put(url, files={"file": ("l.png", bad, "image/png")})
        assert r.status_code == 422 and r.json()["errors"][0]["code"] == "UNSUPPORTED_FILE_TYPE", bad[:20]
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'
    assert admin_api.put(url, files={"file": ("l.svg", svg, "image/svg+xml")}).status_code == 422


def test_s6_un_logo_svg_heredado_se_sirve_como_descarga(admin_api: Api, world: World, db: Session) -> None:
    from erp.modules.core.models import Company

    c = db.execute(
        select(Company).where(Company.id == world.company_a).execution_options(skip_tenant=True)
    ).scalar_one()
    c.logo, c.logo_mime = b"<svg/>", "image/svg+xml"
    db.commit()
    r = admin_api.get(f"{API}/companies/current/logo")
    assert r.headers["content-disposition"].startswith("attachment")


# ------------------------------------------------------------------ S8
@pytest.mark.parametrize("path", ["/users", "/products", "/inventory/stock"])
def test_s8_pagina_enorme_da_422_no_500(admin_api: Api, path: str) -> None:
    assert admin_api.get(f"{API}{path}", params={"page": 10**12}).status_code == 422
    assert admin_api.get(f"{API}{path}", params={"page": 100_000}).status_code == 200


# ------------------------------------------------------------------ S4
def test_s4_cuerpo_json_grande_413_antes_de_autenticar(client: Api) -> None:
    big = b'{"email":"a@a.test","password":"' + b"x" * (1024 * 1024 + 10) + b'"}'
    r = client.post(f"{API}/auth/login", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413 and r.json()["code"] == "PAYLOAD_TOO_LARGE"
    # sin sesion y a un endpoint protegido: 413 (no 401) porque se corta antes de autenticar
    r = client.post(f"{API}/users", content=big, headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_s4_cuerpo_chunked_sin_content_length_tambien_se_corta(client: Api) -> None:
    def gen() -> object:
        for _ in range(20):
            yield b"x" * 100_000

    r = client.post(
        f"{API}/auth/login",
        content=gen(),
        headers={"Content-Type": "application/json"},  # type: ignore[arg-type]
    )
    assert r.status_code == 413 and r.json()["code"] == "PAYLOAD_TOO_LARGE"


def test_s4_multipart_usa_max_upload_mb(admin_api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    from erp.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    blob = b"\x89PNG" + b"0" * (1024 * 1024 + 200_000)
    r = admin_api.put(f"{API}/companies/current/logo", files={"file": ("l.png", blob, "image/png")})
    assert r.status_code == 413 and r.json()["code"] == "PAYLOAD_TOO_LARGE"
    # un JSON de 1,2 MB (limite 1 MB) tambien
    r = admin_api.post(f"{API}/users", content=b" " * 1_200_000, headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_s4_cuerpos_normales_no_se_ven_afectados(admin_api: Api) -> None:
    assert admin_api.get(f"{API}/auth/me").status_code == 200


# ------------------------------------------------------------------ S7
def _req(peer: str, xff: str | None) -> object:
    from starlette.requests import Request

    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": (peer, 1234)})


def test_s7_xff_se_ignora_sin_proxies_de_confianza(monkeypatch: pytest.MonkeyPatch) -> None:
    from erp.shared.rate_limit import client_ip

    assert client_ip(_req("127.0.0.1", "6.6.6.6")) == "127.0.0.1"  # type: ignore[arg-type]


def test_s7_trusted_proxies_admite_cidr(monkeypatch: pytest.MonkeyPatch) -> None:
    from erp.config import get_settings
    from erp.shared.rate_limit import client_ip

    monkeypatch.setattr(get_settings(), "trusted_proxies", ["10.0.0.0/8"])
    assert client_ip(_req("10.1.2.3", "203.0.113.9, 10.9.9.9")) == "203.0.113.9"  # type: ignore[arg-type]
    # un cliente falsificando la cabecera no se hace pasar por otro: se toma la primera IP no confiable por la derecha
    assert client_ip(_req("10.1.2.3", "1.1.1.1, 203.0.113.9")) == "203.0.113.9"  # type: ignore[arg-type]
    assert client_ip(_req("192.0.2.5", "1.1.1.1")) == "192.0.2.5"  # par fuera de la red: se ignora XFF  # type: ignore[arg-type]


def test_s7_saltos_de_confianza_vercel_mas_render(monkeypatch: pytest.MonkeyPatch) -> None:
    from erp.config import get_settings
    from erp.shared.rate_limit import client_ip

    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 2)
    # Vercel anade al visitante, Render anade la IP de Vercel
    assert client_ip(_req("10.0.0.7", "198.51.100.4, 76.76.21.1")) == "198.51.100.4"  # type: ignore[arg-type]
    # el visitante intenta falsificar: su valor queda a la izquierda y no se usa
    assert client_ip(_req("10.0.0.7", "6.6.6.6, 198.51.100.4, 76.76.21.1")) == "198.51.100.4"  # type: ignore[arg-type]
    assert client_ip(_req("10.0.0.7", None)) == "10.0.0.7"  # type: ignore[arg-type]


def test_s7_uvicorn_arranca_sin_confiar_en_proxy_headers() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    assert "--no-proxy-headers" in (root / "docker-entrypoint.sh").read_text()
    assert "--no-proxy-headers" in (root.parents[1] / "tools" / "dev.sh").read_text()


# ------------------------------------------------------------------ S9
def test_s9_pdf_solo_permite_data_urls(monkeypatch: pytest.MonkeyPatch) -> None:
    import weasyprint

    from erp.shared import pdf

    seen: dict[str, object] = {}
    real = weasyprint.HTML

    def spy(*a: object, **kw: object) -> object:
        seen.update(kw)
        return real(*a, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(weasyprint, "HTML", spy)
    ctx = {
        "company": {"legal_name": "X", "tax_id": "1", "address": ""}, "title": "T", "number": "1", "date": "01/01/2026",
        "partner": {"name": "P", "tax_id": None, "address": None}, "partner_label": "Cliente", "currency": "EUR",
        "notes": None, "show_prices": False, "extra": [], "totals": None, "installments": [], "watermark": None,
        "footer": None, "lines": [],
    }  # fmt: skip
    with contextlib.suppress(Exception):  # el contenido del contexto no importa: solo el fetcher
        pdf.render_pdf(ctx)
    fetcher = seen.get("url_fetcher")
    assert fetcher is not None
    for bad in ("file:///etc/passwd", "http://169.254.169.254/latest", "https://example.com/x.png", "ftp://h/x"):
        with pytest.raises(ValueError):
            fetcher.fetch(bad)  # type: ignore[attr-defined]


def test_s9_csv_escapa_tab_cr_y_pipe() -> None:
    from erp.shared.csv_export import _fmt

    for evil in ("=1+1", "+1+1", "-1+a", "@SUM(A1)", "\tcmd", "\rcmd", "|calc"):
        assert _fmt(evil, False).startswith("'"), evil
    assert _fmt("normal", False) == "normal" and _fmt("-5", False) == "-5"


def test_s9_website_de_terceros_solo_http_https(admin_api: Api) -> None:
    for bad in ("javascript:alert(1)", "ftp://x.test", "file:///etc/passwd", "x.test"):
        r = admin_api.post(f"{API}/customers", json={"name": "Cli", "website": bad})
        assert r.status_code == 422 and r.json()["errors"][0]["field"] == "website", bad
    assert admin_api.post(f"{API}/customers", json={"name": "Cli", "website": "https://x.test"}).status_code == 201
    assert admin_api.post(f"{API}/suppliers", json={"name": "Prov", "website": "javascript:1"}).status_code == 422
