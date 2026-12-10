"""Ventas I (S5): presupuestos, pedidos con reservas de stock y albaranes."""

from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.conftest import Api, World
from tests.factories import API, TODAY, TODAY_DATE, Json, SalesKit, ok, rand_uuid, user_with_role

YEAR = TODAY_DATE.year


@pytest.fixture
def kit(admin_api: Api) -> SalesKit:
    return SalesKit(admin_api)


def _quote(api: Api, kit: SalesKit, lines: list[Json] | None = None, **extra: object) -> Json:
    body = {
        "partner_id": kit.customer["id"],
        "valid_until": (TODAY_DATE + timedelta(days=15)).isoformat(),
        "lines": lines if lines is not None else [kit.sline(kit.lap, "2", "749")],
        **extra,
    }
    return ok(api.post(f"{API}/sales/quotes", json=body), 201)


def _reserved_integrity(db: Session) -> int:
    return int(db.execute(text("select count(*) from v_reservation_integrity")).scalar_one())


# ---------------------------------------------------------------- presupuestos
def test_presupuesto_ciclo_y_caducidad_calculada(admin_api: Api, kit: SalesKit) -> None:
    q = _quote(admin_api, kit, [kit.sline(kit.lap, "2", "749"), kit.sline(kit.srv, "1", "60.005")])
    assert q["number"] == f"PRE-{YEAR}-0001" and q["status"] == "draft" and q["effective_status"] == "draft"
    assert q["totals"]["subtotal"] == "1558.01" and q["totals"]["total"] == "1885.19"
    assert q["lines"][0]["tax_ids"] == [kit.stax["id"]]  # IVA de venta por defecto del producto
    assert (
        admin_api.post(f"{API}/sales/quotes/{q['id']}/accept", json={"version": q["version"]}).status_code == 409
    )  # no enviado
    s = ok(admin_api.post(f"{API}/sales/quotes/{q['id']}/send", json={"version": q["version"]}))
    assert s["status"] == "sent" and s["partner"]["name"] == "Oficinas Mediterraneo"
    # editar uno enviado lo devuelve a borrador
    e = ok(admin_api.patch(f"{API}/sales/quotes/{q['id']}", json={"version": s["version"], "notes": "Con instalacion"}))
    assert e["status"] == "draft" and e["notes"] == "Con instalacion"
    s = ok(admin_api.post(f"{API}/sales/quotes/{q['id']}/send", json={"version": e["version"]}))
    a = ok(admin_api.post(f"{API}/sales/quotes/{q['id']}/accept", json={"version": s["version"]}))
    assert a["status"] == "accepted"

    # caducado: `expired` se calcula (sent + valid_until < hoy), no se guarda
    old = ok(
        admin_api.post(
            f"{API}/sales/quotes",
            json={
                "partner_id": kit.customer["id"],
                "date": (TODAY_DATE - timedelta(days=10)).isoformat(),
                "valid_until": (TODAY_DATE - timedelta(days=1)).isoformat(),
                "lines": [kit.sline(kit.mon, "1", "100")],
            },
        ),
        201,
    )
    so = ok(admin_api.post(f"{API}/sales/quotes/{old['id']}/send", json={"version": old["version"]}))
    assert so["status"] == "sent" and so["effective_status"] == "expired"
    acc = admin_api.post(f"{API}/sales/quotes/{old['id']}/accept", json={"version": so["version"]})
    assert acc.status_code == 409 and acc.json()["code"] == "QUOTE_EXPIRED"
    assert ok(admin_api.get(f"{API}/sales/quotes", params={"status": "expired"}))["total"] == 1
    assert ok(admin_api.get(f"{API}/sales/quotes", params={"status": "sent"}))["total"] == 0
    assert (
        ok(admin_api.get(f"{API}/sales/quotes", params={"status": "expired"}))["items"][0]["effective_status"]
        == "expired"
    )
    ro = ok(
        admin_api.post(
            f"{API}/sales/quotes/{old['id']}/reopen",
            json={"version": so["version"], "valid_until": (TODAY_DATE + timedelta(days=30)).isoformat()},
        )
    )
    assert ro["status"] == "draft"
    # rechazo con motivo (RC-28)
    s2 = ok(admin_api.post(f"{API}/sales/quotes/{old['id']}/send", json={"version": ro["version"]}))
    rj = ok(
        admin_api.post(
            f"{API}/sales/quotes/{old['id']}/reject", json={"version": s2["version"], "reason": "Precio alto"}
        )
    )
    assert rj["status"] == "rejected" and rj["reject_reason"] == "Precio alto"
    # validez anterior a la fecha
    bad = admin_api.post(
        f"{API}/sales/quotes",
        json={
            "partner_id": kit.customer["id"],
            "date": TODAY,
            "valid_until": (TODAY_DATE - timedelta(days=1)).isoformat(),
            "lines": [],
        },
    )
    assert bad.status_code == 422
    # duplicar
    dup = ok(admin_api.post(f"{API}/sales/quotes/{q['id']}/duplicate"), 201)
    assert (
        dup["number"] == f"PRE-{YEAR}-0003"
        and dup["status"] == "draft"
        and len(dup["lines"]) == 2
        and dup["totals"]["total"] == q["totals"]["total"]
    )


def test_presupuesto_a_pedido_y_validaciones(admin_api: Api, kit: SalesKit) -> None:
    q = _quote(admin_api, kit)
    r = admin_api.post(
        f"{API}/sales/quotes/{q['id']}/convert-to-order", json={"version": q["version"], "warehouse_id": kit.wh["id"]}
    )
    assert r.status_code == 409 and r.json()["code"] == "QUOTE_NOT_ACCEPTED"
    s = ok(admin_api.post(f"{API}/sales/quotes/{q['id']}/send", json={"version": q["version"]}))
    a = ok(admin_api.post(f"{API}/sales/quotes/{q['id']}/accept", json={"version": s["version"]}))
    o = ok(
        admin_api.post(
            f"{API}/sales/quotes/{q['id']}/convert-to-order",
            json={"version": a["version"], "warehouse_id": kit.wh["id"], "promised_date": TODAY},
        ),
        201,
    )
    assert o["status"] == "draft" and o["quote_id"] == q["id"] and o["lines"][0]["quote_line_id"] == q["lines"][0]["id"]
    assert o["totals"]["total"] == q["totals"]["total"] and o["related"][0]["type"] == "sales_quote"
    again = admin_api.post(
        f"{API}/sales/quotes/{q['id']}/convert-to-order", json={"version": a["version"], "warehouse_id": kit.wh["id"]}
    )
    assert again.status_code == 409 and again.json()["code"] == "ALREADY_CONVERTED"
    assert (
        admin_api.post(f"{API}/sales/quotes/{q['id']}/cancel", json={"version": a["version"]}).json()["code"]
        == "ALREADY_CONVERTED"
    )
    assert ok(admin_api.get(f"{API}/sales/quotes/{q['id']}"))["order_id"] == o["id"]
    # validaciones del documento
    sup = kit.supplier["id"]
    r = admin_api.post(f"{API}/sales/quotes", json={"partner_id": sup, "valid_until": TODAY, "lines": []})
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "PARTNER_NOT_CUSTOMER"
    ok(admin_api.post(f"{API}/products/{kit.lap['id']}/deactivate", json={"version": kit.lap["version"]}))
    r = admin_api.post(
        f"{API}/sales/quotes",
        json={"partner_id": kit.customer["id"], "valid_until": TODAY, "lines": [kit.sline(kit.lap, "1", "1")]},
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "PRODUCT_INACTIVE"
    r = admin_api.post(
        f"{API}/sales/quotes",
        json={
            "partner_id": kit.customer["id"],
            "valid_until": TODAY,
            "lines": [kit.sline(kit.mon, "1", "1", tax_ids=[kit.tax["id"]])],
        },
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "TAX_SCOPE_MISMATCH"  # IVA soportado en una venta


# ---------------------------------------------------------------- pedidos y reservas
def test_reservas_parcial_disponible_reintento_y_anulacion(admin_api: Api, kit: SalesKit, db: Session) -> None:
    kit.stock_up(kit.lap, "10", "500")
    o1 = kit.sorder([kit.sline(kit.lap, "6", "749")])
    assert (
        o1["number"] == f"PED-{YEAR}-0001"
        and o1["lines"][0]["qty_reserved"] == "6.00"
        and o1["delivery_status"] == "pending"
    )
    row = ok(admin_api.get(f"{API}/inventory/stock", params={"product_id": kit.lap["id"]}))["items"][0]
    assert (row["on_hand"], row["reserved"], row["available"]) == ("10.00", "6.00", "4.00")
    # el segundo pedido solo reserva lo disponible (reserva parcial)
    o2 = kit.sorder([kit.sline(kit.lap, "8", "749")])
    assert o2["lines"][0]["qty_reserved"] == "4.00" and o2["status"] == "confirmed"
    pl = ok(admin_api.get(f"{API}/sales/orders/{o2['id']}/pending-lines", params={"for": "delivery"}))
    assert pl[0]["pending"] == "8.00" and pl[0]["reserved"] == "4.00"
    summary = ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["stock_summary"]
    assert summary == {"on_hand": "10.00", "reserved": "10.00", "available": "0.00", "incoming": "0.00"}
    assert _reserved_integrity(db) == 0
    # llega mas mercancia y se reintenta la reserva
    kit.stock_up(kit.lap, "5", "500")
    cur = kit.get_order(o2)
    r = ok(admin_api.post(f"{API}/sales/orders/{o2['id']}/reserve", json={"version": cur["version"]}))
    assert r["lines"][0]["qty_reserved"] == "8.00"
    assert ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["stock_summary"]["available"] == "1.00"
    # anular libera las reservas
    c = ok(
        admin_api.post(
            f"{API}/sales/orders/{o1['id']}/cancel",
            json={"version": kit.get_order(o1)["version"], "reason": "Cliente desiste"},
        )
    )
    assert c["status"] == "cancelled" and c["lines"][0]["qty_reserved"] == "0.00"
    assert ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["stock_summary"]["available"] == "7.00"
    assert _reserved_integrity(db) == 0
    # un cancelado no se reserva ni se confirma
    assert admin_api.post(f"{API}/sales/orders/{o1['id']}/reserve", json={"version": c["version"]}).status_code == 409


def test_pedido_borrador_edicion_y_estados(admin_api: Api, kit: SalesKit) -> None:
    o = kit.sorder([kit.sline(kit.lap, "2", "100"), kit.sline(kit.srv, "3", "50")], confirm=False)
    assert o["status"] == "draft" and o["totals"]["subtotal"] == "350.00" and o["lines"][0]["qty_reserved"] == "0.00"
    assert [x["deliverable"] for x in o["lines"]] == [True, False]
    p = ok(
        admin_api.patch(
            f"{API}/sales/orders/{o['id']}",
            json={
                "version": o["version"],
                "promised_date": TODAY,
                "lines": [
                    {"id": o["lines"][1]["id"], "product_id": kit.srv["id"], "quantity": "4", "unit_price": "50"}
                ],
            },
        )
    )
    assert len(p["lines"]) == 1 and p["totals"]["subtotal"] == "200.00" and p["promised_date"] == TODAY
    empty = ok(
        admin_api.post(
            f"{API}/sales/orders", json={"partner_id": kit.customer["id"], "warehouse_id": kit.wh["id"], "lines": []}
        ),
        201,
    )
    r = admin_api.post(f"{API}/sales/orders/{empty['id']}/confirm", json={"version": empty["version"]})
    assert r.status_code == 422 and r.json()["code"] == "EMPTY_ORDER"
    c = ok(admin_api.post(f"{API}/sales/orders/{o['id']}/confirm", json={"version": p["version"]}))
    assert c["status"] == "confirmed" and c["delivery_status"] == "delivered"  # solo servicios: nada que entregar
    assert (
        admin_api.patch(f"{API}/sales/orders/{o['id']}", json={"version": c["version"], "notes": "x"}).status_code
        == 409
    )
    lst = ok(admin_api.get(f"{API}/sales/orders", params={"status": "confirmed", "delivery_status": "delivered"}))
    assert lst["total"] == 1 and lst["items"][0]["warehouse"]["code"] == "CEN"
    assert admin_api.get(f"{API}/sales/orders/export").status_code == 200
    assert admin_api.get(f"{API}/sales/orders/{rand_uuid()}").status_code == 404


# ---------------------------------------------------------------- albaranes
def test_albaran_valida_stock_a_coste_medio_y_consume_reserva(admin_api: Api, kit: SalesKit, db: Session) -> None:
    kit.stock_up(kit.lap, "12", "520")
    kit.receive(kit.order([kit.line(kit.lap, "10", "535")]))  # coste medio (12*520+10*535)/22
    avg = ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["avg_cost"]
    assert avg == "526.818182"
    o = kit.sorder([kit.sline(kit.lap, "10", "749"), kit.sline(kit.srv, "2", "60")])
    # entrega parcial 4 y luego el resto
    d1 = kit.deliver(o, [(0, "4")], validate=False)
    assert d1["status"] == "draft" and d1["number"] == f"ALB-{YEAR}-0001" and d1["lines"][0]["unit_cost"] is None
    row = ok(admin_api.get(f"{API}/inventory/stock", params={"product_id": kit.lap["id"]}))["items"][0]
    assert row["on_hand"] == "22.00" and row["reserved"] == "10.00"  # el borrador no mueve stock ni reservas
    v1 = ok(admin_api.post(f"{API}/sales/deliveries/{d1['id']}/validate", json={"version": d1["version"]}))
    assert v1["status"] == "validated" and v1["validated_at"] and v1["lines"][0]["unit_cost"] == "526.818182"
    row = ok(admin_api.get(f"{API}/inventory/stock", params={"product_id": kit.lap["id"]}))["items"][0]
    assert (row["on_hand"], row["reserved"], row["available"]) == ("18.00", "6.00", "12.00")  # consume 4 de la reserva
    cur = kit.get_order(o)
    assert (
        cur["delivery_status"] == "partial"
        and cur["lines"][0]["qty_delivered"] == "4.00"
        and cur["lines"][0]["qty_reserved"] == "6.00"
    )
    mv = ok(admin_api.get(f"{API}/inventory/moves", params={"move_type": "sale_out"}))["items"]
    assert (
        len(mv) == 1
        and mv[0]["quantity"] == "4.00"
        and mv[0]["unit_cost"] == "526.818182"
        and mv[0]["source"]["number"] == d1["number"]
    )
    assert _reserved_integrity(db) == 0
    d2 = kit.deliver(cur)  # todo lo pendiente
    assert [x["quantity"] for x in d2["lines"]] == ["6.00"]
    fin = kit.get_order(o)
    assert fin["delivery_status"] == "delivered" and fin["lines"][0]["qty_reserved"] == "0.00"
    row = ok(admin_api.get(f"{API}/inventory/stock", params={"product_id": kit.lap["id"]}))["items"][0]
    assert (row["on_hand"], row["reserved"]) == ("12.00", "0.00")
    assert ok(admin_api.get(f"{API}/inventory/integrity-check"))["ok"] is True and _reserved_integrity(db) == 0
    # kardex: coste medio estable en las salidas
    k = ok(admin_api.get(f"{API}/inventory/products/{kit.lap['id']}/kardex"))
    assert [r["balance_qty"] for r in k["rows"]] == ["12.00", "22.00", "18.00", "12.00"] and k["rows"][-1][
        "avg_cost_after"
    ] == "526.818182"
    # nada pendiente
    r = admin_api.post(f"{API}/sales/deliveries", json={"order_id": o["id"]})
    assert r.status_code == 409 and r.json()["code"] == "NOTHING_TO_DELIVER"
    # relacionados
    rel = ok(admin_api.get(f"{API}/documents/sales_order/{o['id']}/related"))
    assert [x["type"] for x in rel["targets"]] == ["sales_delivery", "sales_delivery"]
    reld = ok(admin_api.get(f"{API}/documents/sales_delivery/{d1['id']}/related"))
    assert reld["origin"][0]["id"] == o["id"] and reld["targets"][-1]["type"] == "stock_move"


def test_albaran_validaciones_y_stock_insuficiente(admin_api: Api, kit: SalesKit) -> None:
    kit.stock_up(kit.lap, "5", "500")
    o1 = kit.sorder([kit.sline(kit.lap, "5", "749")])  # reserva todo
    o2 = kit.sorder([kit.sline(kit.lap, "3", "749")])  # sin disponible: sin reserva
    assert o2["lines"][0]["qty_reserved"] == "0.00"
    d = ok(admin_api.post(f"{API}/sales/deliveries", json={"order_id": o2["id"]}), 201)
    r = admin_api.post(f"{API}/sales/deliveries/{d['id']}/validate", json={"version": d["version"]})
    assert r.status_code == 409 and r.json()["code"] == "INSUFFICIENT_STOCK"
    e = r.json()["errors"][0]
    assert (
        e["field"] == "lines[0].quantity" and e["params"]["available"] == "0.00" and e["params"]["requested"] == "3.00"
    )
    assert ok(admin_api.get(f"{API}/sales/deliveries/{d['id']}"))["status"] == "draft"
    # el pedido con reserva si puede entregar
    kit.deliver(o1)
    # cantidades y lineas
    big = kit.sorder([kit.sline(kit.mon, "2", "159"), kit.sline(kit.srv, "1", "60")])
    r = admin_api.post(
        f"{API}/sales/deliveries",
        json={"order_id": big["id"], "lines": [{"order_line_id": big["lines"][0]["id"], "quantity": "3"}]},
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "QUANTITY_EXCEEDS_PENDING"
    r = admin_api.post(
        f"{API}/sales/deliveries",
        json={"order_id": big["id"], "lines": [{"order_line_id": big["lines"][1]["id"], "quantity": "1"}]},
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "SERVICE_LINE_NOT_DELIVERABLE"
    dr = ok(
        admin_api.post(
            f"{API}/sales/deliveries",
            json={
                "order_id": big["id"],
                "date": TODAY,
                "notes": "Horario de manana",
                "lines": [{"order_line_id": big["lines"][0]["id"], "quantity": "1"}],
            },
        ),
        201,
    )
    p = ok(
        admin_api.patch(
            f"{API}/sales/deliveries/{dr['id']}",
            json={
                "version": dr["version"],
                "lines": [{"order_line_id": big["lines"][0]["id"], "quantity": "2"}],
                "notes": None,
            },
        )
    )
    assert p["lines"][0]["quantity"] == "2.00" and p["notes"] is None
    c = ok(admin_api.post(f"{API}/sales/deliveries/{dr['id']}/cancel", json={"version": p["version"]}))
    assert c["status"] == "cancelled"
    assert (
        admin_api.post(f"{API}/sales/deliveries/{dr['id']}/validate", json={"version": c["version"]}).status_code == 409
    )
    # no se cancela un pedido con albaranes
    r = admin_api.post(
        f"{API}/sales/orders/{o1['id']}/cancel", json={"version": kit.get_order(o1)["version"], "reason": "tarde ya"}
    )
    assert r.status_code == 409 and r.json()["code"] == "ORDER_HAS_DELIVERIES_OR_INVOICES"
    # pedidos en borrador no se entregan
    dft = kit.sorder([kit.sline(kit.mon, "1", "1")], confirm=False)
    r = admin_api.post(f"{API}/sales/deliveries", json={"order_id": dft["id"]})
    assert r.status_code == 409 and r.json()["code"] == "ORDER_NOT_CONFIRMED"
    assert ok(admin_api.get(f"{API}/sales/deliveries", params={"status": "validated"}))["total"] == 1
    assert admin_api.get(f"{API}/sales/deliveries/export").status_code == 200


def test_pdf_de_presupuesto_pedido_y_albaran(admin_api: Api, kit: SalesKit) -> None:
    kit.stock_up(kit.lap, "5", "500")
    q = _quote(admin_api, kit)
    o = kit.sorder([kit.sline(kit.lap, "2", "749")])
    d = kit.deliver(o)
    for path in (f"quotes/{q['id']}", f"orders/{o['id']}", f"deliveries/{d['id']}"):
        r = admin_api.get(f"{API}/sales/{path}/pdf")
        assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    assert admin_api.get(f"{API}/sales/deliveries/{d['id']}/pdf", params={"prices": "true"}).content.startswith(b"%PDF")


# ---------------------------------------------------------------- permisos y aislamiento
def test_permisos_de_ventas_por_rol(admin_api: Api, kit: SalesKit, db: Session, world: World) -> None:
    for email, role in (("almacen@a.test", "Almacén"), ("compras@a.test", "Compras"), ("gerente@a.test", "Gerente")):
        user_with_role(db, world, email, role)

    def login(email: str) -> Api:
        c = Api(admin_api.app, base_url="http://testserver", raise_server_exceptions=False)
        c.login(email)
        return c

    ventas, almacen, compras, gerente = (
        login("ventas@a.test"),
        login("almacen@a.test"),
        login("compras@a.test"),
        login("gerente@a.test"),
    )
    kit.stock_up(kit.lap, "5", "500")
    body = {"partner_id": kit.customer["id"], "warehouse_id": kit.wh["id"], "lines": [kit.sline(kit.lap, "1", "749")]}
    o = ok(ventas.post(f"{API}/sales/orders", json=body), 201)
    ok(ventas.post(f"{API}/sales/orders/{o['id']}/confirm", json={"version": o["version"]}))
    assert (
        compras.get(f"{API}/sales/orders").status_code == 403
        and compras.post(f"{API}/sales/quotes", json={}).status_code == 403
    )
    assert almacen.get(f"{API}/sales/orders/{o['id']}").status_code == 200  # sales.%.view
    assert almacen.post(f"{API}/sales/orders", json=body).status_code == 403
    cur = kit.get_order(o)
    d = ok(almacen.post(f"{API}/sales/deliveries", json={"order_id": o["id"]}), 201)  # Almacen crea y valida albaranes
    v = ok(almacen.post(f"{API}/sales/deliveries/{d['id']}/validate", json={"version": d["version"]}))
    assert v["lines"][0]["unit_cost"] is not None  # Almacen tiene view_cost
    got = ventas.get(f"{API}/sales/deliveries/{d['id']}").json()
    assert got["lines"][0]["unit_cost"] is None  # Ventas no ve costes
    assert (
        gerente.get(f"{API}/sales/orders").status_code == 200
        and gerente.get(f"{API}/sales/invoices").status_code == 200
    )
    assert (
        almacen.post(f"{API}/sales/invoices", json={"partner_id": kit.customer["id"], "lines": []}).status_code == 403
    )
    del cur


def test_aislamiento_entre_empresas_en_ventas(admin_api: Api, kit: SalesKit, world: World) -> None:
    kit.stock_up(kit.lap, "5", "500")
    q = _quote(admin_api, kit)
    o = kit.sorder([kit.sline(kit.lap, "2", "749")])
    d = kit.deliver(o)
    ok(admin_api.post(f"{API}/auth/session/company", json={"company_id": str(world.company_b)}))
    for path in (
        f"quotes/{q['id']}",
        f"orders/{o['id']}",
        f"deliveries/{d['id']}",
        f"quotes/{q['id']}/pdf",
        f"orders/{o['id']}/pending-lines",
    ):
        assert admin_api.get(f"{API}/sales/{path}").status_code == 404, path
    for path in ("quotes", "orders", "deliveries", "invoices"):
        assert ok(admin_api.get(f"{API}/sales/{path}"))["total"] == 0
    assert admin_api.post(f"{API}/sales/orders/{o['id']}/confirm", json={"version": 1}).status_code == 404
    assert admin_api.post(f"{API}/sales/deliveries/{d['id']}/validate", json={"version": 1}).status_code == 404
    assert admin_api.post(f"{API}/sales/quotes/{q['id']}/convert-to-order", json={"version": 1}).status_code == 404
    r = admin_api.post(
        f"{API}/sales/orders", json={"partner_id": kit.customer["id"], "warehouse_id": kit.wh["id"], "lines": []}
    )
    assert r.status_code == 422  # cliente y almacen de otra empresa
    assert admin_api.post(f"{API}/sales/deliveries", json={"order_id": o["id"]}).status_code == 404
