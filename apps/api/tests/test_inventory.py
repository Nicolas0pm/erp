"""Inventario (S3): kardex, coste medio, stock negativo, inmutabilidad, ajustes, integridad, costes visibles."""

import uuid
from datetime import date
from decimal import Decimal as D

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from erp.modules.inventory import public as inv
from erp.shared.context import RequestContext, set_ctx
from tests.conftest import Api, World
from tests.factories import API, TODAY, TODAY_DATE, Kit, ok, user_with_role


@pytest.fixture
def kit(admin_api: Api) -> Kit:
    return Kit(admin_api)


def _issue(db: Session, world: World, product_id: str, wh_id: str, qty: str) -> None:
    """No hay modulo de ventas aun: emula la salida `sale_out` por la API publica de inventario."""
    set_ctx(db, RequestContext(user_id=world.admin.id, company_id=world.company_a, system=True))
    inv.issue_stock(
        db,
        inv.MoveSpec(
            product_id=uuid.UUID(product_id),
            warehouse_id=uuid.UUID(wh_id),
            move_type="sale_out",
            quantity=D(qty),
            unit_cost=None,
            move_date=TODAY_DATE,
            source_type="sales_delivery",
            source_id=uuid.uuid4(),
        ),
    )
    db.flush()


def test_kardex_y_coste_medio_caso_del_seed(admin_api: Api, kit: Kit, db: Session, world: World) -> None:
    """LAP-001: entran 12 a 520, salen 5, entran 10 a 535 => coste medio 528.823529 y saldo 17 (docs/06 §6.3)."""
    kit.receive(kit.order([kit.line(kit.lap, "12", "520")]))
    _issue(db, world, kit.lap["id"], kit.wh["id"], "5")
    kit.receive(kit.order([kit.line(kit.lap, "10", "535")]))

    k = ok(admin_api.get(f"{API}/inventory/products/{kit.lap['id']}/kardex", params={"warehouse_id": kit.wh["id"]}))
    rows = k["rows"]
    assert [r["move"]["move_type"] for r in rows] == ["purchase_in", "sale_out", "purchase_in"]
    assert [r["balance_qty"] for r in rows] == ["12.00", "7.00", "17.00"]
    assert [r["qty_in"] for r in rows] == ["12.00", "0.00", "10.00"]
    assert [r["qty_out"] for r in rows] == ["0.00", "5.00", "0.00"]
    assert [r["move"]["unit_cost"] for r in rows] == [
        "520.00",
        "520.00",
        "535.00",
    ]  # la salida se valora al coste medio
    assert [r["avg_cost_after"] for r in rows] == ["520.00", "520.00", "528.823529"]
    assert [r["balance_value"] for r in rows] == ["6240.00", "3640.00", "8990.00"]
    assert k["opening"] == {"quantity": "0.00", "value": "0.00"} and k["total"] == 3
    assert rows[0]["move"]["source"]["type"] == "purchase_receipt" and rows[0]["move"]["source"]["number"].startswith(
        "REC-"
    )

    prod = ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))
    assert prod["avg_cost"] == "528.823529"
    assert prod["stock_summary"] == {"on_hand": "17.00", "reserved": "0.00", "available": "17.00", "incoming": "0.00"}

    # saldo inicial y paginacion: la ventana continua el saldo entre paginas
    p2 = ok(admin_api.get(f"{API}/inventory/products/{kit.lap['id']}/kardex", params={"page": 2, "page_size": 2}))
    assert [r["balance_qty"] for r in p2["rows"]] == ["17.00"] and p2["total"] == 3
    tomorrow = ok(admin_api.get(f"{API}/inventory/products/{kit.lap['id']}/kardex", params={"date_from": "2999-01-01"}))
    assert tomorrow["rows"] == [] and tomorrow["opening"]["quantity"] == "17.00"

    # integridad: saldo = suma de movimientos
    assert ok(admin_api.get(f"{API}/inventory/integrity-check")) == {"ok": True, "mismatches": []}


def test_coste_medio_por_empresa_con_varios_almacenes(admin_api: Api, kit: Kit) -> None:
    kit.receive(kit.order([kit.line(kit.lap, "10", "500")], warehouse=kit.wh))
    kit.receive(kit.order([kit.line(kit.lap, "10", "600")], warehouse=kit.wh2))
    assert ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["avg_cost"] == "550.00"  # unico coste por empresa
    assert kit.stock(kit.lap, kit.wh) == "10.00" and kit.stock(kit.lap, kit.wh2) == "10.00"
    total = ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["stock_summary"]["on_hand"]
    assert total == "20.00"


def _adj(api: Api, kit: Kit, lines: list[dict], wh: dict | None = None, reason: str = "Recuento fisico") -> dict:  # type: ignore[type-arg]
    return ok(
        api.post(
            f"{API}/inventory/adjustments",
            json={"warehouse_id": (wh or kit.wh)["id"], "reason": reason, "lines": lines},
        ),
        201,
    )


def test_stock_negativo_rechazado_con_detalle_por_linea(admin_api: Api, kit: Kit) -> None:
    kit.receive(kit.order([kit.line(kit.lap, "3", "520")]))
    a = _adj(admin_api, kit, [{"product_id": kit.lap["id"], "quantity_delta": "-5"}])
    r = admin_api.post(f"{API}/inventory/adjustments/{a['id']}/confirm", json={"version": a["version"]})
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_STOCK"
    err = r.json()["errors"][0]
    assert (
        err["field"] == "lines[0].quantity_delta"
        and err["params"]["available"] == "3.00"
        and err["params"]["requested"] == "5.00"
    )
    assert kit.stock(kit.lap) == "3.00"  # nada cambio
    assert ok(admin_api.get(f"{API}/inventory/adjustments/{a['id']}"))["status"] == "draft"


def test_stock_negativo_permitido_en_almacen_configurado(admin_api: Api, kit: Kit) -> None:
    kit.receive(kit.order([kit.line(kit.lap, "3", "520")]))
    ok(
        admin_api.patch(
            f"{API}/inventory/warehouses/{kit.wh['id']}",
            json={"version": kit.wh["version"], "allow_negative_stock": True},
        )
    )
    a = _adj(admin_api, kit, [{"product_id": kit.lap["id"], "quantity_delta": "-5"}])
    ok(admin_api.post(f"{API}/inventory/adjustments/{a['id']}/confirm", json={"version": a["version"]}))
    assert kit.stock(kit.lap) == "-2.00"
    neg = ok(admin_api.get(f"{API}/inventory/stock", params={"only_negative": "true"}))
    assert neg["total"] == 1 and neg["items"][0]["on_hand"] == "-2.00"
    assert ok(admin_api.get(f"{API}/inventory/integrity-check"))["ok"] is True


def test_la_bd_rechaza_negativo_aunque_el_servicio_no_lo_compruebe(
    db: Session, admin_api: Api, kit: Kit, world: World
) -> None:
    """Red de seguridad (trigger ERP03): record_move sin check_availability sigue sin dejar saldo negativo."""
    from erp.shared.errors import AppError

    set_ctx(db, RequestContext(user_id=world.admin.id, company_id=world.company_a, system=True))
    with pytest.raises(AppError) as e:
        inv.record_move(
            db,
            inv.MoveSpec(
                uuid.UUID(kit.lap["id"]),
                uuid.UUID(kit.wh["id"]),
                "adjustment_out",
                D("1"),
                None,
                TODAY_DATE,
                "inventory_adjustment",
                uuid.uuid4(),
            ),
        )
    assert e.value.status == 409 and e.value.code == "INSUFFICIENT_STOCK"


def test_movimientos_inmutables(db: Session, admin_api: Api, kit: Kit) -> None:
    kit.receive(kit.order([kit.line(kit.lap, "2", "520")]))
    with pytest.raises(DBAPIError) as e:
        db.execute(text("update stock_moves set quantity = 99"))
    assert getattr(e.value.orig, "sqlstate", None) == "ERP10"
    db.rollback()
    kit.receive(kit.order([kit.line(kit.lap, "1", "520")]))
    with pytest.raises(DBAPIError) as e2:
        db.execute(text("delete from stock_moves"))
    assert getattr(e2.value.orig, "sqlstate", None) == "ERP10"
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(text("truncate stock_moves"))
    db.rollback()


def test_la_api_no_expone_creacion_de_movimientos(admin_api: Api) -> None:
    assert admin_api.post(f"{API}/inventory/moves", json={}).status_code == 405
    spec = admin_api.get(f"{API}/openapi.json").json()["paths"]
    assert set(spec["/api/v1/inventory/moves"]) == {"get"}


def test_producto_no_almacenable_no_admite_ajuste(admin_api: Api, kit: Kit) -> None:
    r = admin_api.post(
        f"{API}/inventory/adjustments",
        json={
            "warehouse_id": kit.wh["id"],
            "reason": "Prueba",
            "lines": [{"product_id": kit.srv["id"], "quantity_delta": "1"}],
        },
    )
    assert r.status_code == 422 and r.json()["errors"][0] == {
        "field": "lines[0].product_id",
        "code": "PRODUCT_NOT_STORABLE",
        "params": {},
    }


def test_ajuste_flujo_borrador_confirmado_y_numeracion(admin_api: Api, kit: Kit) -> None:
    a1 = _adj(admin_api, kit, [{"product_id": kit.lap["id"], "quantity_delta": "10", "unit_cost": "500"}])
    a2 = _adj(admin_api, kit, [{"product_id": kit.mon["id"], "quantity_delta": "4"}])
    year = date.today().year
    assert (a1["number"], a2["number"]) == (f"AJ-{year}-0001", f"AJ-{year}-0002") and a1["status"] == "draft"
    # motivo obligatorio (>= 3 caracteres) y delta distinto de cero
    bad = admin_api.post(
        f"{API}/inventory/adjustments", json={"warehouse_id": kit.wh["id"], "reason": " a ", "lines": []}
    )
    assert bad.status_code == 422
    zero = admin_api.post(
        f"{API}/inventory/adjustments",
        json={
            "warehouse_id": kit.wh["id"],
            "reason": "Prueba",
            "lines": [{"product_id": kit.lap["id"], "quantity_delta": "0"}],
        },
    )
    assert zero.status_code == 422
    # borrador editable (reemplazo de lineas); version obligatoria
    p = ok(
        admin_api.patch(
            f"{API}/inventory/adjustments/{a1['id']}",
            json={
                "version": a1["version"],
                "reason": "Alta inicial",
                "lines": [
                    {
                        "id": a1["lines"][0]["id"],
                        "product_id": kit.lap["id"],
                        "quantity_delta": "12",
                        "unit_cost": "520",
                    }
                ],
            },
        )
    )
    assert p["lines"][0]["quantity_delta"] == "12.00" and p["reason"] == "Alta inicial"
    stale = admin_api.patch(
        f"{API}/inventory/adjustments/{a1['id']}", json={"version": a1["version"], "reason": "x y z"}
    )
    assert stale.status_code == 409 and stale.json()["code"] == "VERSION_CONFLICT"
    c = ok(admin_api.post(f"{API}/inventory/adjustments/{a1['id']}/confirm", json={"version": p["version"]}))
    assert (
        c["status"] == "confirmed"
        and c["confirmed_at"]
        and len(c["related"]) == 1
        and c["related"][0]["type"] == "stock_move"
    )
    # sin stock previo, el coste indicado fija el coste medio
    assert ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["avg_cost"] == "520.00"
    # confirmado: no se edita ni se cancela ni se vuelve a confirmar
    for method, path, body in (
        ("patch", "", {"version": c["version"], "reason": "otra"}),
        ("post", "/cancel", {"version": c["version"]}),
        ("post", "/confirm", {"version": c["version"]}),
    ):
        r = getattr(admin_api, method)(f"{API}/inventory/adjustments/{a1['id']}{path}", json=body)
        assert r.status_code == 409 and r.json()["code"] == "INVALID_STATE_TRANSITION"
    # el coste solo se admite si no hay stock
    again = admin_api.post(
        f"{API}/inventory/adjustments",
        json={
            "warehouse_id": kit.wh["id"],
            "reason": "Mas",
            "lines": [{"product_id": kit.lap["id"], "quantity_delta": "1", "unit_cost": "9"}],
        },
    )
    assert again.status_code == 422 and again.json()["errors"][0]["code"] == "UNIT_COST_NOT_ALLOWED"
    # cancelar un borrador
    x = ok(admin_api.post(f"{API}/inventory/adjustments/{a2['id']}/cancel", json={"version": a2["version"]}))
    assert x["status"] == "cancelled"
    lst = ok(admin_api.get(f"{API}/inventory/adjustments", params={"status": "confirmed"}))
    assert lst["total"] == 1 and lst["items"][0]["lines_count"] == 1


def test_numeracion_sin_saltos_si_falla_la_operacion(admin_api: Api, kit: Kit) -> None:
    bad = admin_api.post(
        f"{API}/inventory/adjustments",
        json={
            "warehouse_id": kit.wh["id"],
            "reason": "Mal",
            "lines": [{"product_id": kit.srv["id"], "quantity_delta": "1"}],
        },
    )
    assert bad.status_code == 422  # fallo tras reservar numero: la transaccion se revierte
    ok_a = _adj(admin_api, kit, [{"product_id": kit.lap["id"], "quantity_delta": "1"}])
    assert ok_a["number"].endswith("-0001")


def test_permisos_de_inventario_por_rol(client: Api, admin_api: Api, kit: Kit, db: Session, world: World) -> None:
    for email, role in (("gerente@a.test", "Gerente"), ("almacen@a.test", "Almacén"), ("compras@a.test", "Compras")):
        user_with_role(db, world, email, role)
    a = _adj(admin_api, kit, [{"product_id": kit.lap["id"], "quantity_delta": "5"}])
    kit.receive(kit.order([kit.line(kit.lap, "2", "520")]))

    # Compras ve stock (con costes) pero no puede ver ni crear ajustes
    compras = Api(admin_api.app, base_url="http://testserver", raise_server_exceptions=False)
    compras.login("compras@a.test")
    assert compras.get(f"{API}/inventory/stock").json()["items"][0]["avg_cost"] == "520.00"
    assert compras.get(f"{API}/inventory/adjustments").status_code == 403
    assert compras.post(f"{API}/inventory/adjustments", json={}).status_code == 403
    assert compras.get(f"{API}/inventory/integrity-check").status_code == 403

    # Ventas ve stock pero SIN costes (masterdata.product.view_cost)
    ventas = Api(admin_api.app, base_url="http://testserver", raise_server_exceptions=False)
    ventas.login("ventas@a.test")
    row = ventas.get(f"{API}/inventory/stock").json()["items"][0]
    assert row["avg_cost"] is None and row["value"] is None
    mv = ventas.get(f"{API}/inventory/moves").json()["items"][0]
    assert mv["unit_cost"] is None and mv["total_value"] is None
    k = ventas.get(f"{API}/inventory/products/{kit.lap['id']}/kardex").json()
    assert k["rows"][0]["avg_cost_after"] is None and k["opening"]["value"] is None
    assert ventas.get(f"{API}/products/{kit.lap['id']}").json()["avg_cost"] is None
    assert ventas.post(f"{API}/inventory/adjustments/{a['id']}/confirm", json={"version": 1}).status_code == 403

    # Gerente aprueba ajustes creados por otros; no los crea
    gerente = Api(admin_api.app, base_url="http://testserver", raise_server_exceptions=False)
    gerente.login("gerente@a.test")
    assert (
        gerente.post(
            f"{API}/inventory/adjustments", json={"warehouse_id": kit.wh["id"], "reason": "Prueba", "lines": []}
        ).status_code
        == 403
    )
    done = gerente.post(f"{API}/inventory/adjustments/{a['id']}/confirm", json={"version": a["version"]})
    assert done.status_code == 200 and done.json()["confirmed_by"]["name"] == "gerente"
    assert gerente.get(f"{API}/inventory/integrity-check").status_code == 403  # sin inventory.stock.approve


def test_aislamiento_entre_empresas(admin_api: Api, kit: Kit, world: World) -> None:
    kit.receive(kit.order([kit.line(kit.lap, "5", "520")]))
    a = _adj(admin_api, kit, [{"product_id": kit.lap["id"], "quantity_delta": "1"}])
    pid = kit.lap["id"]
    ok(admin_api.post(f"{API}/auth/session/company", json={"company_id": str(world.company_b)}))
    assert ok(admin_api.get(f"{API}/inventory/stock"))["total"] == 0
    assert ok(admin_api.get(f"{API}/inventory/moves"))["total"] == 0
    assert admin_api.get(f"{API}/inventory/products/{pid}/kardex").status_code == 404
    assert admin_api.get(f"{API}/inventory/adjustments/{a['id']}").status_code == 404
    assert admin_api.post(f"{API}/inventory/adjustments/{a['id']}/confirm", json={"version": 1}).status_code == 404
    assert admin_api.get(f"{API}/inventory/adjustments").json()["total"] == 0
    assert ok(admin_api.get(f"{API}/inventory/integrity-check"))["ok"] is True
    # un ajuste de B no puede usar el almacen ni el producto de A
    r = admin_api.post(
        f"{API}/inventory/adjustments", json={"warehouse_id": kit.wh["id"], "reason": "Cruce", "lines": []}
    )
    assert r.status_code == 422


def test_integrity_check_detecta_desajustes(admin_api: Api, kit: Kit, db: Session) -> None:
    kit.receive(kit.order([kit.line(kit.lap, "5", "520")]))
    db.execute(text("update stock_levels set qty_on_hand = qty_on_hand + 1"))  # tampering
    r = ok(admin_api.get(f"{API}/inventory/integrity-check"))
    assert r["ok"] is False and r["mismatches"][0]["level_qty"] == "6.00" and r["mismatches"][0]["moves_qty"] == "5.00"


def test_stock_filtros_orden_paginacion_y_exportacion(admin_api: Api, kit: Kit) -> None:
    kit.receive(kit.order([kit.line(kit.lap, "5", "520"), kit.line(kit.mon, "7", "105")]))
    s = ok(admin_api.get(f"{API}/inventory/stock", params={"q": "mon"}))
    assert s["total"] == 1 and s["items"][0]["product"]["sku"] == "MON-001" and s["items"][0]["value"] == "735.00"
    srt = ok(admin_api.get(f"{API}/inventory/stock", params={"sort": "-on_hand", "page_size": 1}))
    assert srt["items"][0]["product"]["sku"] == "MON-001" and srt["page_size"] == 1 and srt["total"] == 2
    assert admin_api.get(f"{API}/inventory/stock", params={"sort": "evil"}).status_code == 400
    assert admin_api.get(f"{API}/inventory/stock", params={"page_size": 1000}).status_code == 422
    assert (
        ok(admin_api.get(f"{API}/inventory/stock", params={"only_with_stock": "true", "warehouse_id": kit.wh2["id"]}))[
            "total"
        ]
        == 0
    )
    mv = ok(
        admin_api.get(
            f"{API}/inventory/moves",
            params={"move_type": "purchase_in", "date_from": TODAY, "source_type": "purchase_receipt"},
        )
    )
    assert mv["total"] == 2
    csv = admin_api.get(f"{API}/inventory/stock/export")
    assert csv.status_code == 200 and "LAP-001" in csv.text and csv.text.startswith("﻿sku;")
    assert "coste_medio" in csv.text
    assert admin_api.get(f"{API}/inventory/moves/export").status_code == 200


def test_almacen_con_existencias_no_se_desactiva(admin_api: Api, kit: Kit) -> None:
    kit.receive(kit.order([kit.line(kit.lap, "5", "520")]))
    r = admin_api.post(f"{API}/inventory/warehouses/{kit.wh['id']}/deactivate", json={"version": kit.wh["version"]})
    assert r.status_code == 409 and r.json()["code"] == "WAREHOUSE_HAS_STOCK"


def test_producto_con_movimientos_no_cambia_de_unidad(admin_api: Api, kit: Kit) -> None:
    kit.receive(kit.order([kit.line(kit.lap, "5", "520")]))
    r = admin_api.patch(f"{API}/products/{kit.lap['id']}", json={"version": 1, "type": "consumable"})
    assert r.status_code == 409 and r.json()["code"] == "UOM_LOCKED"
