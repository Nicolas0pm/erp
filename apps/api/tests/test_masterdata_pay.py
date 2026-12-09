"""Monedas, tipos de cambio, condiciones y metodos de pago, almacenes (RF-MAE-008/012, RF-INV-001)."""

import uuid
from decimal import Decimal

from tests.conftest import Api, World

API = "/api/v1"


def test_monedas_habilitar_y_moneda_base(admin_api: Api) -> None:
    cur = admin_api.get(f"{API}/currencies").json()
    eur = next(c for c in cur if c["code"] == "EUR")
    assert eur["enabled"] and eur["is_base"] and len(cur) > 30
    assert [c["code"] for c in admin_api.get(f"{API}/currencies", params={"enabled_only": "true"}).json()] == ["EUR"]
    r = admin_api.put(f"{API}/currencies/EUR/enabled", json={"enabled": False})
    assert r.status_code == 409 and r.json()["code"] == "BASE_CURRENCY"
    assert admin_api.put(f"{API}/currencies/USD/enabled", json={"enabled": True}).status_code == 204
    assert admin_api.put(f"{API}/currencies/ZZZ/enabled", json={"enabled": True}).status_code == 404
    assert {c["code"] for c in admin_api.get(f"{API}/currencies", params={"enabled_only": "true"}).json()} == {
        "EUR",
        "USD",
    }


def test_tipos_de_cambio(admin_api: Api) -> None:
    no_enabled = admin_api.post(f"{API}/currencies/USD/rates", json={"date": "2026-12-01", "rate": "0.945"})
    assert no_enabled.status_code == 422 and no_enabled.json()["errors"][0]["code"] == "CURRENCY_NOT_ENABLED"
    admin_api.put(f"{API}/currencies/USD/enabled", json={"enabled": True})
    assert (
        admin_api.post(f"{API}/currencies/USD/rates", json={"date": "2026-12-01", "rate": "0.945"}).status_code == 201
    )
    dup = admin_api.post(f"{API}/currencies/USD/rates", json={"date": "2026-12-01", "rate": "0.95"})
    assert dup.status_code == 409 and dup.json()["code"] == "DUPLICATE"
    admin_api.post(f"{API}/currencies/USD/rates", json={"date": "2026-12-10", "rate": "0.93"})
    assert admin_api.post(f"{API}/currencies/USD/rates", json={"date": "2026-12-11", "rate": "0"}).status_code == 422
    assert admin_api.post(f"{API}/currencies/EUR/rates", json={"date": "2026-12-11", "rate": "1.1"}).status_code == 422
    page = admin_api.get(f"{API}/currencies/USD/rates").json()
    assert page["total"] == 2 and page["items"][0]["date"] == "2026-12-10" and page["items"][0]["rate"] == "0.93"
    assert admin_api.get(f"{API}/currencies/USD/rates", params={"date_from": "2026-12-05"}).json()["total"] == 1
    assert admin_api.get(f"{API}/currencies/USD/rate-on", params={"date": "2026-12-05"}).json() == {
        "date": "2026-12-01",
        "rate": "0.945",
    }
    nr = admin_api.get(f"{API}/currencies/USD/rate-on", params={"date": "2026-11-01"})
    assert nr.status_code == 404 and nr.json()["code"] == "NO_RATE"
    assert admin_api.get(f"{API}/currencies/EUR/rate-on", params={"date": "2026-11-01"}).json()["rate"] == "1.00"


def test_condiciones_de_pago_y_simulacion(admin_api: Api) -> None:
    bad = admin_api.post(
        f"{API}/payment-terms",
        json={"name": "Mal", "lines": [{"percent": "50", "days": 30}, {"percent": "40", "days": 60}]},
    )
    assert bad.status_code == 422 and bad.json()["errors"][0]["code"] == "PERCENT_SUM_NOT_100"
    t = admin_api.post(
        f"{API}/payment-terms",
        json={
            "name": "30/60",
            "lines": [{"percent": "50", "days": 30}, {"percent": "50", "days": 60, "end_of_month": True}],
        },
    )
    assert t.status_code == 201
    term = t.json()
    assert [ln["percent"] for ln in term["lines"]] == ["50.00", "50.00"]
    assert (
        admin_api.post(f"{API}/payment-terms", json={"name": "30/60", "lines": [{"percent": "100", "days": 0}]}).json()[
            "code"
        ]
        == "DUPLICATE"
    )
    sim = admin_api.get(
        f"{API}/payment-terms/{term['id']}/simulate", params={"date": "2026-01-15", "amount": "100.01"}
    ).json()
    assert sim == [{"due_date": "2026-02-14", "amount": "50.01"}, {"due_date": "2026-03-31", "amount": "50.00"}]
    assert sum(Decimal(x["amount"]) for x in sim) == Decimal("100.01")
    up = admin_api.patch(
        f"{API}/payment-terms/{term['id']}", json={"version": 1, "lines": [{"percent": "100", "days": 45}]}
    )
    assert up.status_code == 200 and len(up.json()["lines"]) == 1 and up.json()["version"] == 2
    bad_up = admin_api.patch(
        f"{API}/payment-terms/{term['id']}", json={"version": 2, "lines": [{"percent": "99", "days": 45}]}
    )
    assert bad_up.status_code == 422
    assert admin_api.delete(f"{API}/payment-terms/{term['id']}").status_code == 204
    assert admin_api.get(f"{API}/payment-terms/{term['id']}").status_code == 404
    assert (
        admin_api.get(
            f"{API}/payment-terms/{uuid.uuid4()}/simulate", params={"date": "2026-01-15", "amount": "10"}
        ).status_code
        == 404
    )


def test_metodos_de_pago(admin_api: Api) -> None:
    m = admin_api.post(f"{API}/payment-methods", json={"name": "Transferencia", "code": "TRF", "kind": "transfer"})
    assert m.status_code == 201
    mid = m.json()["id"]
    assert (
        admin_api.post(f"{API}/payment-methods", json={"name": "Otra", "code": "TRF", "kind": "other"}).json()["code"]
        == "DUPLICATE"
    )
    assert (
        admin_api.post(f"{API}/payment-methods", json={"name": "Raro", "code": "RR", "kind": "bitcoin"}).status_code
        == 422
    )
    up = admin_api.patch(
        f"{API}/payment-methods/{mid}", json={"version": 1, "name": "Transferencia bancaria", "is_active": False}
    )
    assert up.status_code == 200 and up.json()["is_active"] is False and up.json()["version"] == 2
    assert [x["code"] for x in admin_api.get(f"{API}/payment-methods").json()] == ["TRF"]
    assert admin_api.get(f"{API}/payment-methods/{mid}").json()["name"] == "Transferencia bancaria"
    assert admin_api.delete(f"{API}/payment-methods/{mid}").status_code == 204


def test_almacenes(admin_api: Api, client: Api, world: World) -> None:
    w = admin_api.post(
        f"{API}/inventory/warehouses",
        json={
            "code": "CEN",
            "name": "Central",
            "allow_negative_stock": True,
            "address": {"street": "Poligono 5", "city": "Madrid", "country_code": "ES"},
        },
    )
    assert w.status_code == 201 and w.json()["address"]["city"] == "Madrid" and w.json()["allow_negative_stock"]
    wid = w.json()["id"]
    assert (
        admin_api.post(f"{API}/inventory/warehouses", json={"code": "CEN", "name": "Otra"}).json()["code"]
        == "DUPLICATE"
    )
    up = admin_api.patch(f"{API}/inventory/warehouses/{wid}", json={"version": 1, "name": "Almacen Central"})
    assert up.status_code == 200 and up.json()["name"] == "Almacen Central"
    assert (
        admin_api.patch(f"{API}/inventory/warehouses/{wid}", json={"version": 1, "name": "x"}).json()["code"]
        == "VERSION_CONFLICT"
    )
    off = admin_api.post(f"{API}/inventory/warehouses/{wid}/deactivate", json={"version": 2}).json()
    assert off["is_active"] is False
    assert admin_api.get(f"{API}/inventory/warehouses", params={"is_active": "true"}).json() == []
    assert len(admin_api.get(f"{API}/inventory/warehouses").json()) == 1
    # el vendedor puede verlos (RC-13) pero no crearlos
    client.login("ventas@a.test")
    assert client.get(f"{API}/inventory/warehouses").status_code == 200
    assert client.post(f"{API}/inventory/warehouses", json={"code": "X", "name": "x"}).status_code == 403
