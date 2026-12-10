"""Compras (S4): ordenes, recepciones parciales, facturas de proveedor, pagos, eventos, permisos y aislamiento."""

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from tests.conftest import Api, World
from tests.factories import API, TODAY, TODAY_DATE, Kit, ok, rand_uuid, user_with_role

YEAR = TODAY_DATE.year


@pytest.fixture
def kit(admin_api: Api) -> Kit:
    return Kit(admin_api)


def _events(db: Session, event_type: str) -> list[dict]:  # type: ignore[type-arg]
    rows = db.execute(
        text(
            "select payload, aggregate_id, schema_version, accounting_status from domain_events where event_type = :t order by occurred_at, id"
        ),
        {"t": event_type},
    ).all()
    return [
        {"payload": r.payload, "aggregate_id": r.aggregate_id, "v": r.schema_version, "status": r.accounting_status}
        for r in rows
    ]


# ---------------------------------------------------------------- ordenes de compra
def test_orden_borrador_numerada_con_totales_y_estados(admin_api: Api, kit: Kit) -> None:
    o = ok(
        admin_api.post(
            f"{API}/purchases/orders",
            json={
                "partner_id": kit.supplier["id"],
                "warehouse_id": kit.wh["id"],
                "expected_date": TODAY,
                "lines": [kit.line(kit.lap, "12", "520"), kit.line(kit.srv, "2", "50.005", discount_percent="10")],
            },
        ),
        201,
    )
    assert o["status"] == "draft" and o["number"] == f"OC-{YEAR}-0001" and o["prices_include_tax"] is False
    # el IVA soportado por defecto del producto y la condicion de pago del proveedor se heredan
    assert o["lines"][0]["tax_ids"] == [kit.tax["id"]] and o["payment_term_id"] == kit.term["id"]
    assert (
        o["totals"]["subtotal"] == "6330.01"
        and o["totals"]["tax_total"] == "1329.30"
        and o["totals"]["total"] == "7659.31"
    )
    assert o["totals"]["tax_breakdown"][0]["base"] == "6330.01"
    assert [x["receivable"] for x in o["lines"]] == [True, False] and o["receipt_status"] == "pending"
    assert o["partner"]["name"] == "Distribuciones Tech" and o["warehouse"]["code"] == "CEN"
    c = ok(admin_api.post(f"{API}/purchases/orders/{o['id']}/confirm", json={"version": o["version"]}))
    assert c["status"] == "confirmed"
    # confirmada: no se edita
    r = admin_api.patch(f"{API}/purchases/orders/{o['id']}", json={"version": c["version"], "notes": "x"})
    assert r.status_code == 409 and r.json()["code"] == "INVALID_STATE_TRANSITION"
    assert (
        admin_api.post(f"{API}/purchases/orders/{o['id']}/confirm", json={"version": c["version"]}).status_code == 409
    )


def test_orden_validaciones(admin_api: Api, kit: Kit) -> None:
    base = {"partner_id": kit.supplier["id"], "warehouse_id": kit.wh["id"]}
    cust = ok(admin_api.post(f"{API}/customers", json={"name": "Cliente"}), 201)
    r = admin_api.post(f"{API}/purchases/orders", json={**base, "partner_id": cust["id"], "lines": []})
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "PARTNER_NOT_SUPPLIER"
    sale_tax = ok(admin_api.post(f"{API}/taxes", json={"name": "IVA 21", "rate": "21", "scope": "sale"}), 201)
    r = admin_api.post(
        f"{API}/purchases/orders", json={**base, "lines": [kit.line(kit.lap, "1", "1", tax_ids=[sale_tax["id"]])]}
    )
    assert r.status_code == 422 and r.json()["errors"][0] == {
        "field": "lines[0].tax_ids",
        "code": "TAX_SCOPE_MISMATCH",
        "params": {},
    }
    r = admin_api.post(f"{API}/purchases/orders", json={**base, "currency_code": "USD", "lines": []})
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "CURRENCY_NOT_SUPPORTED"
    r = admin_api.post(f"{API}/purchases/orders", json={**base, "lines": [kit.line(kit.lap, "0", "1")]})
    assert r.status_code == 422
    r = admin_api.post(
        f"{API}/purchases/orders",
        json={**base, "lines": [{"product_id": kit.lap["id"], "quantity": 1, "unit_price": "1"}]},
    )
    assert r.status_code == 422  # un number JSON se rechaza: los importes son string
    r = admin_api.post(f"{API}/purchases/orders", json={**base, "warehouse_id": rand_uuid(), "lines": []})
    assert r.status_code == 422 and r.json()["errors"][0]["field"] == "warehouse_id"
    r = admin_api.post(f"{API}/purchases/orders", json={**base, "lines": [{"quantity": "1", "unit_price": "5"}]})
    assert (
        r.status_code == 422 and r.json()["errors"][0]["code"] == "REQUIRED"
    )  # sin producto: descripcion y unidad obligatorias
    # orden sin lineas no se confirma
    e = ok(admin_api.post(f"{API}/purchases/orders", json={**base, "lines": []}), 201)
    r = admin_api.post(f"{API}/purchases/orders/{e['id']}/confirm", json={"version": e["version"]})
    assert r.status_code == 422 and r.json()["code"] == "EMPTY_ORDER"
    assert admin_api.get(f"{API}/purchases/orders/{rand_uuid()}").status_code == 404


def test_edicion_de_borrador_reemplaza_lineas_y_recalcula(admin_api: Api, kit: Kit) -> None:
    o = ok(
        admin_api.post(
            f"{API}/purchases/orders",
            json={
                "partner_id": kit.supplier["id"],
                "warehouse_id": kit.wh["id"],
                "lines": [kit.line(kit.lap, "1", "100"), kit.line(kit.mon, "2", "50")],
            },
        ),
        201,
    )
    l1, l2 = o["lines"]
    p = ok(
        admin_api.patch(
            f"{API}/purchases/orders/{o['id']}",
            json={
                "version": o["version"],
                "notes": "Urgente",
                "expected_date": TODAY,
                "lines": [
                    {"id": l2["id"], "product_id": kit.mon["id"], "quantity": "4", "unit_price": "50"},
                    kit.line(kit.srv, "1", "10"),
                ],
            },
        )
    )
    assert [x["description"] for x in p["lines"]] == ["Monitor 24", "Servicio"]  # l1 borrada; l2 sube a la posicion 1
    assert (
        p["lines"][0]["id"] == l2["id"]
        and p["lines"][0]["quantity"] == "4.00"
        and l1["id"] not in [x["id"] for x in p["lines"]]
    )
    assert p["totals"]["subtotal"] == "210.00" and p["notes"] == "Urgente" and p["expected_date"] == TODAY
    q = ok(
        admin_api.patch(f"{API}/purchases/orders/{o['id']}", json={"version": p["version"], "prices_include_tax": True})
    )
    assert q["totals"]["total"] == "210.00" and q["totals"]["subtotal"] == "173.55"  # precios con IVA incluido
    stale = admin_api.patch(f"{API}/purchases/orders/{o['id']}", json={"version": 1, "notes": "x"})
    assert stale.status_code == 409 and stale.json()["code"] == "VERSION_CONFLICT"
    bad = admin_api.patch(
        f"{API}/purchases/orders/{o['id']}",
        json={
            "version": q["version"],
            "lines": [
                {"id": rand_uuid(), "quantity": "1", "unit_price": "1", "description": "x", "uom_id": kit.uom["id"]}
            ],
        },
    )
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "lines[0].id"


def test_unidades_de_medida_y_coste_neto_de_impuestos(admin_api: Api, kit: Kit) -> None:
    """Una docena a 1210 con IVA incluido (21%) y 10% de descuento: 12 uds a (1210*0.9/1.21)/12 = 75 cada una."""
    o = kit.order(
        [kit.line(kit.lap, "1", "1210", uom_id=kit.doc["id"], discount_percent="10")], prices_include_tax=True
    )
    assert o["totals"]["total"] == "1089.00" and o["totals"]["subtotal"] == "900.00"
    r = kit.receive(o)
    assert r["lines"][0]["unit_cost"] == "75.00" and r["lines"][0]["uom"]["code"] == "DOC"
    assert kit.stock(kit.lap) == "12.00"
    assert ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["avg_cost"] == "75.00"
    other = ok(
        admin_api.post(
            f"{API}/uom-categories",
            json={"name": "Peso", "reference_uom": {"code": "KG", "name": "Kg", "rounding": "1"}},
        ),
        201,
    )["uoms"][0]
    r2 = admin_api.post(
        f"{API}/purchases/orders",
        json={
            "partner_id": kit.supplier["id"],
            "warehouse_id": kit.wh["id"],
            "lines": [kit.line(kit.lap, "1", "1", uom_id=other["id"])],
        },
    )
    assert r2.status_code == 422 and r2.json()["errors"][0]["code"] == "UOM_CATEGORY_MISMATCH"


def test_anular_y_cerrar_ordenes(admin_api: Api, kit: Kit) -> None:
    d = ok(
        admin_api.post(
            f"{API}/purchases/orders",
            json={
                "partner_id": kit.supplier["id"],
                "warehouse_id": kit.wh["id"],
                "lines": [kit.line(kit.lap, "1", "1")],
            },
        ),
        201,
    )
    # el motivo es obligatorio
    assert (
        admin_api.post(
            f"{API}/purchases/orders/{d['id']}/cancel", json={"version": d["version"], "reason": "x"}
        ).status_code
        == 422
    )
    c = ok(
        admin_api.post(
            f"{API}/purchases/orders/{d['id']}/cancel", json={"version": d["version"], "reason": "Error de alta"}
        )
    )
    assert c["status"] == "cancelled" and c["cancel_reason"] == "Error de alta"
    assert (
        admin_api.post(
            f"{API}/purchases/orders/{d['id']}/cancel", json={"version": c["version"], "reason": "otra vez"}
        ).status_code
        == 409
    )
    # con recepciones no se anula; se puede cerrar tras recibir parcialmente (RC-28: close_reason)
    o = kit.order([kit.line(kit.lap, "10", "520")])
    kit.receive(o, [(0, "4")])
    cur = ok(admin_api.get(f"{API}/purchases/orders/{o['id']}"))
    r = admin_api.post(
        f"{API}/purchases/orders/{o['id']}/cancel", json={"version": cur["version"], "reason": "Ya no lo queremos"}
    )
    assert r.status_code == 409 and r.json()["code"] == "ORDER_HAS_RECEIPTS_OR_INVOICES"
    assert cur["status"] == "received_partial"
    cl = ok(
        admin_api.post(
            f"{API}/purchases/orders/{o['id']}/close",
            json={"version": cur["version"], "reason": "El proveedor no envia mas"},
        )
    )
    assert cl["status"] == "closed" and cl["close_reason"] == "El proveedor no envia mas"
    # cerrada: deja de estar pendiente de recibir
    assert ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["stock_summary"]["incoming"] == "0.00"
    # RC-27: close solo desde confirmada o recibida parcialmente; una `received` no se cierra
    o2 = kit.order([kit.line(kit.mon, "1", "1")])
    kit.receive(o2)
    done = ok(admin_api.get(f"{API}/purchases/orders/{o2['id']}"))
    assert done["status"] == "received"
    assert (
        admin_api.post(
            f"{API}/purchases/orders/{o2['id']}/close", json={"version": done["version"], "reason": "cerrar"}
        ).status_code
        == 409
    )


# ---------------------------------------------------------------- recepciones
def test_recepciones_parciales_stock_pendiente_y_estados(admin_api: Api, kit: Kit) -> None:
    o = kit.order([kit.line(kit.lap, "10", "520"), kit.line(kit.srv, "1", "100")], expected_date=TODAY)
    assert (
        ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["stock_summary"]["incoming"] == "10.00"
    )  # pendiente de recibir
    inc = ok(admin_api.get(f"{API}/inventory/stock", params={"product_id": kit.lap["id"]}))
    assert inc["items"] == []  # sin saldo no hay fila de stock (el pendiente se ve en el producto)
    pl = ok(admin_api.get(f"{API}/purchases/orders/{o['id']}/pending-lines", params={"for": "receipt"}))
    assert len(pl) == 1 and pl[0]["pending"] == "10.00" and pl[0]["sku"] == "LAP-001"  # el servicio no se recibe

    r1 = kit.receive(o, [(0, "4")], validate=False)
    assert r1["status"] == "draft" and r1["number"] == f"REC-{YEAR}-0001" and r1["lines"][0]["unit_cost"] == "520.00"
    assert kit.stock(kit.lap) == "0.00"  # el borrador no mueve stock
    v1 = ok(admin_api.post(f"{API}/purchases/receipts/{r1['id']}/validate", json={"version": r1["version"]}))
    assert v1["status"] == "validated" and v1["validated_at"]
    assert kit.stock(kit.lap, kit.wh) == "4.00"
    cur = ok(admin_api.get(f"{API}/purchases/orders/{o['id']}"))
    assert (
        cur["status"] == "received_partial"
        and cur["receipt_status"] == "partial"
        and cur["lines"][0]["qty_received"] == "4.00"
    )
    assert ok(admin_api.get(f"{API}/products/{kit.lap['id']}"))["stock_summary"] == {
        "on_hand": "4.00",
        "reserved": "0.00",
        "available": "4.00",
        "incoming": "6.00",
    }
    row = ok(admin_api.get(f"{API}/inventory/stock", params={"product_id": kit.lap["id"]}))["items"][0]
    assert row["incoming"] == "6.00" and row["on_hand"] == "4.00"

    # no se puede recibir mas de lo pendiente
    r = admin_api.post(
        f"{API}/purchases/receipts",
        json={"order_id": o["id"], "lines": [{"order_line_id": cur["lines"][0]["id"], "quantity": "7"}]},
    )
    assert r.status_code == 422 and r.json()["errors"][0] == {
        "field": "lines[0].quantity",
        "code": "QUANTITY_EXCEEDS_PENDING",
        "params": {},
    }
    r = admin_api.post(
        f"{API}/purchases/receipts",
        json={"order_id": o["id"], "lines": [{"order_line_id": cur["lines"][1]["id"], "quantity": "1"}]},
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "ORDER_LINE_NOT_RECEIVABLE"

    # dos borradores a la vez: al validar el segundo se recalcula lo pendiente
    ra = kit.receive(cur, [(0, "6")], validate=False)
    rb = kit.receive(cur, [(0, "6")], validate=False)
    ok(admin_api.post(f"{API}/purchases/receipts/{ra['id']}/validate", json={"version": ra["version"]}))
    bad = admin_api.post(f"{API}/purchases/receipts/{rb['id']}/validate", json={"version": rb["version"]})
    assert (
        bad.status_code == 409 and bad.json()["code"] == "ORDER_NOT_CONFIRMED"
    )  # la orden ya esta recibida por completo
    assert kit.stock(kit.lap) == "10.00"
    fin = ok(admin_api.get(f"{API}/purchases/orders/{o['id']}"))
    assert fin["status"] == "received" and fin["receipt_status"] == "received"
    # el borrador sobrante se anula; el validado no
    cb = ok(admin_api.post(f"{API}/purchases/receipts/{rb['id']}/cancel", json={"version": rb["version"]}))
    assert cb["status"] == "cancelled"
    nv = admin_api.post(
        f"{API}/purchases/receipts/{ra['id']}/cancel",
        json={"version": ok(admin_api.get(f"{API}/purchases/receipts/{ra['id']}"))["version"]},
    )
    assert nv.status_code == 409 and nv.json()["code"] == "INVALID_STATE_TRANSITION"
    # orden recibida: no admite mas recepciones
    again = admin_api.post(f"{API}/purchases/receipts", json={"order_id": o["id"]})
    assert again.status_code == 409 and again.json()["code"] == "ORDER_NOT_CONFIRMED"
    # validada: inmutable (PATCH 409 y trigger de BD)
    assert (
        admin_api.patch(
            f"{API}/purchases/receipts/{ra['id']}",
            json={"version": ok(admin_api.get(f"{API}/purchases/receipts/{ra['id']}"))["version"], "notes": "x"},
        ).status_code
        == 409
    )
    assert ok(admin_api.get(f"{API}/inventory/integrity-check"))["ok"] is True


def test_recepcion_borrador_edicion_y_sin_pendiente(admin_api: Api, kit: Kit) -> None:
    ordr = ok(
        admin_api.post(
            f"{API}/purchases/orders",
            json={
                "partner_id": kit.supplier["id"],
                "warehouse_id": kit.wh["id"],
                "lines": [kit.line(kit.lap, "10", "520")],
            },
        ),
        201,
    )
    r = admin_api.post(f"{API}/purchases/receipts", json={"order_id": ordr["id"]})
    assert r.status_code == 409 and r.json()["code"] == "ORDER_NOT_CONFIRMED"  # orden en borrador
    o = ok(admin_api.post(f"{API}/purchases/orders/{ordr['id']}/confirm", json={"version": ordr["version"]}))
    rc = ok(
        admin_api.post(f"{API}/purchases/receipts", json={"order_id": o["id"], "supplier_delivery_note": "ALB-77"}), 201
    )
    assert (
        rc["lines"][0]["quantity"] == "10.00"
        and rc["supplier_delivery_note"] == "ALB-77"
        and rc["related"][0]["type"] == "purchase_order"
    )
    p = ok(
        admin_api.patch(
            f"{API}/purchases/receipts/{rc['id']}",
            json={
                "version": rc["version"],
                "date": TODAY,
                "notes": "Llego roto",
                "lines": [{"order_line_id": o["lines"][0]["id"], "quantity": "9"}],
            },
        )
    )
    assert p["lines"][0]["quantity"] == "9.00" and p["notes"] == "Llego roto"
    bad = admin_api.patch(f"{API}/purchases/receipts/{rc['id']}", json={"version": p["version"], "date": "1999-01-01"})
    assert bad.status_code == 409 and bad.json()["code"] == "DATE_OUTSIDE_FISCAL_YEAR"
    lst = ok(admin_api.get(f"{API}/purchases/receipts", params={"order_id": o["id"], "status": "draft"}))
    assert (
        lst["total"] == 1
        and lst["items"][0]["order_number"] == o["number"]
        and lst["items"][0]["warehouse"]["code"] == "CEN"
    )
    assert admin_api.get(f"{API}/purchases/receipts/export").status_code == 200
    # almacen distinto al de la orden
    rw = ok(
        admin_api.post(
            f"{API}/purchases/receipts",
            json={
                "order_id": o["id"],
                "warehouse_id": kit.wh2["id"],
                "lines": [{"order_line_id": o["lines"][0]["id"], "quantity": "1"}],
            },
        ),
        201,
    )
    ok(admin_api.post(f"{API}/purchases/receipts/{rw['id']}/validate", json={"version": rw["version"]}))
    assert kit.stock(kit.lap, kit.wh2) == "1.00"


def test_atomicidad_de_la_validacion_de_recepcion(admin_api: Api, kit: Kit, monkeypatch: pytest.MonkeyPatch) -> None:
    from erp.modules.inventory import public as inv

    o = kit.order([kit.line(kit.lap, "5", "520"), kit.line(kit.mon, "5", "105")])
    r = kit.receive(o, validate=False)
    real, calls = inv.record_move, []

    def boom(db: Session, spec: inv.MoveSpec) -> object:
        calls.append(spec)
        if len(calls) == 2:
            raise RuntimeError("fallo a mitad")
        return real(db, spec)

    monkeypatch.setattr(inv, "record_move", boom)
    res = admin_api.post(f"{API}/purchases/receipts/{r['id']}/validate", json={"version": r["version"]})
    assert res.status_code == 500 and res.json()["code"] == "INTERNAL_ERROR" and "fallo" not in res.text
    monkeypatch.setattr(inv, "record_move", real)
    assert kit.stock(kit.lap) == "0.00" and kit.stock(kit.mon) == "0.00"  # nada persistio
    cur = ok(admin_api.get(f"{API}/purchases/orders/{o['id']}"))
    assert cur["status"] == "confirmed" and cur["lines"][0]["qty_received"] == "0.00"
    assert ok(admin_api.get(f"{API}/purchases/receipts/{r['id']}"))["status"] == "draft"
    assert ok(admin_api.get(f"{API}/inventory/moves"))["total"] == 0
    ok(
        admin_api.post(f"{API}/purchases/receipts/{r['id']}/validate", json={"version": r["version"]})
    )  # reintento correcto
    assert kit.stock(kit.lap) == "5.00"


# ---------------------------------------------------------------- facturas de proveedor
def test_ciclo_completo_compra_factura_y_pagos(admin_api: Api, kit: Kit, db: Session) -> None:
    o = kit.order([kit.line(kit.lap, "10", "520"), kit.line(kit.srv, "1", "100")])
    # no se factura mas de lo recibido: nada recibido -> la linea almacenable no es facturable aun
    pl = ok(admin_api.get(f"{API}/purchases/orders/{o['id']}/pending-lines", params={"for": "invoice"}))
    assert [x["pending"] for x in pl] == ["0.00", "1.00"]
    r = kit.receive(o, [(0, "4")])
    inv = kit.invoice_from_order(o, "F-100")
    assert inv["status"] == "draft" and inv["number"] is None and inv["internal_number"] is None
    assert [(x["description"], x["quantity"]) for x in inv["lines"]] == [("Portatil 14", "4.00"), ("Servicio", "1.00")]
    assert inv["totals"]["subtotal"] == "2180.00" and inv["totals"]["total"] == "2637.80"
    assert {x["id"] for x in inv["related"]} == {o["id"]}

    cf = kit.confirm_invoice(inv)
    assert cf["status"] == "confirmed" and cf["number"] == f"FP-{YEAR}-0001" and cf["internal_number"] == cf["number"]
    assert cf["amount_residual"] == "2637.80" and cf["amount_paid"] == "0.00" and cf["payment_status"] == "pending"
    due = (TODAY_DATE + timedelta(days=30)).isoformat()
    assert cf["due_date"] == due and cf["installments"] == [
        {"due_date": due, "amount": "2637.80", "amount_paid": "0.00"}
    ]
    assert (
        cf["partner"]["name"] == "Distribuciones Tech"
        and cf["series"]["code"] == "FP"
        and cf["fiscal_year_code"] == str(YEAR)
    )
    assert cf["totals"]["tax_breakdown"][0]["amount"] == "457.80"
    ords = ok(admin_api.get(f"{API}/purchases/orders/{o['id']}"))
    assert ords["invoice_status"] == "partial" and [x["qty_invoiced"] for x in ords["lines"]] == ["4.00", "1.00"]
    assert {x["type"] for x in cf["related"]} == {"purchase_order"}

    # lo ya facturado no se vuelve a ofrecer; la orden pide recibir mas antes de facturar mas almacenables
    nothing = admin_api.post(
        f"{API}/purchases/invoices/generate",
        json={"source_type": "order", "source_ids": [o["id"]], "supplier_invoice_number": "F-101"},
    )
    assert nothing.status_code == 409 and nothing.json()["code"] == "NOTHING_TO_INVOICE"

    # pago parcial y total
    def pay(amount: str, expect: int = 201) -> dict:  # type: ignore[type-arg]
        r_ = admin_api.post(
            f"{API}/treasury/payments",
            json={
                "direction": "outbound",
                "partner_id": kit.supplier["id"],
                "amount": amount,
                "payment_method_id": kit.method["id"],
                "reference": "TRF-1",
                "allocations": [{"document_type": "supplier_invoice", "document_id": cf["id"], "amount": amount}],
            },
        )
        assert r_.status_code == expect, r_.text
        return r_.json()  # type: ignore[no-any-return]

    p1 = pay("1000.00")
    assert (
        p1["number"] == f"PG-{YEAR}-0001"
        and p1["status"] == "posted"
        and p1["allocations"][0]["document"]["number"] == cf["number"]
    )
    mid = ok(admin_api.get(f"{API}/purchases/invoices/{cf['id']}"))
    assert (
        mid["payment_status"] == "partial"
        and mid["amount_residual"] == "1637.80"
        and mid["installments"][0]["amount_paid"] == "1000.00"
    )
    over = pay("2000.00", 409)
    assert over["code"] == "AMOUNT_EXCEEDS_RESIDUAL"
    # una factura con pagos no se anula
    c = admin_api.post(
        f"{API}/purchases/invoices/{cf['id']}/cancel", json={"version": mid["version"], "reason": "Error de registro"}
    )
    assert c.status_code == 409 and c.json()["code"] == "INVOICE_HAS_PAYMENTS"
    p2 = pay("1637.80")
    assert ok(admin_api.get(f"{API}/purchases/invoices/{cf['id']}"))["payment_status"] == "paid"
    assert pay("0.01", 409)["code"] == "AMOUNT_EXCEEDS_RESIDUAL"  # idempotencia natural: ya no hay pendiente

    # anular el pago reabre el pendiente
    pc = ok(
        admin_api.post(
            f"{API}/treasury/payments/{p2['id']}/cancel", json={"version": p2["version"], "reason": "Pago duplicado"}
        )
    )
    assert pc["status"] == "cancelled" and pc["cancel_reason"] == "Pago duplicado"
    after = ok(admin_api.get(f"{API}/purchases/invoices/{cf['id']}"))
    assert after["payment_status"] == "partial" and after["amount_residual"] == "1637.80"
    again = admin_api.post(
        f"{API}/treasury/payments/{p2['id']}/cancel", json={"version": pc["version"], "reason": "otra vez"}
    )
    assert again.status_code == 409 and again.json()["code"] == "INVALID_STATE_TRANSITION"

    # eventos contables con payload autosuficiente
    ev = _events(db, "SupplierInvoiceConfirmed")
    assert len(ev) == 1 and ev[0]["v"] == 1 and ev[0]["status"] == "pending" and str(ev[0]["aggregate_id"]) == cf["id"]
    pl_ = ev[0]["payload"]
    assert pl_["partner"]["tax_id"] is None and pl_["partner"]["name"] == "Distribuciones Tech"
    assert (
        pl_["amounts"]["document"] == {"net": "2180.00", "tax": "457.80", "total": "2637.80"}
        and pl_["amounts"]["base"]["total"] == "2637.80"
    )
    assert pl_["tax_breakdown"][0]["ledger_account_code"] is None and pl_["tax_breakdown"][0]["base"] == "2180.00"
    assert (
        pl_["lines"][0]["sku"] == "LAP-001"
        and pl_["lines"][0]["net"] == "2080.00"
        and pl_["installments"][0]["due_date"] == due
    )
    assert pl_["number"] == cf["number"] and pl_["currency_code"] == "EUR"
    posted, cancelled = _events(db, "PaymentPosted"), _events(db, "PaymentCancelled")
    assert [e["payload"]["amount"] for e in posted] == ["1000.00", "1637.80"] and len(cancelled) == 1
    assert posted[0]["payload"]["allocations"][0]["supplier_invoice_number"] == "F-100"
    assert posted[0]["payload"]["payment_method"]["kind"] == "transfer"
    assert len(_events(db, "StockMoveRecorded")) == 1
    assert _events(db, "StockMoveRecorded")[0]["payload"]["move_type"] == "purchase_in"
    assert r["status"] == "validated"


def test_no_se_factura_mas_de_lo_recibido(admin_api: Api, kit: Kit) -> None:
    o = kit.order([kit.line(kit.lap, "10", "520")])
    kit.receive(o, [(0, "4")])
    ol = o["lines"][0]["id"]
    body = {
        "partner_id": kit.supplier["id"],
        "supplier_invoice_number": "F-1",
        "lines": [{**kit.line(kit.lap, "5", "520"), "order_line_id": ol}],
    }
    inv = ok(admin_api.post(f"{API}/purchases/invoices", json=body), 201)
    r = admin_api.post(f"{API}/purchases/invoices/{inv['id']}/confirm", json={"version": inv["version"]})
    assert r.status_code == 422 and r.json()["errors"][0] == {
        "field": "lines[0].quantity",
        "code": "QUANTITY_EXCEEDS_RECEIVED",
        "params": {},
    }
    assert ok(admin_api.get(f"{API}/purchases/invoices/{inv['id']}"))["status"] == "draft"
    # tras recibir el resto se puede
    kit.receive(ok(admin_api.get(f"{API}/purchases/orders/{o['id']}")))
    kit.confirm_invoice(inv)
    # generar con cantidades explicitas por encima de lo pendiente
    g = admin_api.post(
        f"{API}/purchases/invoices/generate",
        json={
            "source_type": "order",
            "source_ids": [o["id"]],
            "supplier_invoice_number": "F-2",
            "lines": [{"source_line_id": ol, "quantity": "6"}],
        },
    )
    assert g.status_code == 422 and g.json()["errors"][0]["code"] == "QUANTITY_EXCEEDS_PENDING"
    ok_g = ok(
        admin_api.post(
            f"{API}/purchases/invoices/generate",
            json={
                "source_type": "order",
                "source_ids": [o["id"]],
                "supplier_invoice_number": "F-2",
                "lines": [{"source_line_id": ol, "quantity": "5"}],
            },
        ),
        201,
    )
    assert ok_g["lines"][0]["quantity"] == "5.00"
    # linea de otro proveedor / inexistente
    bad = admin_api.post(
        f"{API}/purchases/invoices",
        json={
            **body,
            "supplier_invoice_number": "F-3",
            "lines": [{**kit.line(kit.lap, "1", "1"), "order_line_id": rand_uuid()}],
        },
    )
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "lines[0].order_line_id"


def test_factura_desde_recepciones_y_unicidad_del_numero_de_proveedor(admin_api: Api, kit: Kit) -> None:
    o = kit.order([kit.line(kit.lap, "10", "520")])
    r1 = kit.receive(o, [(0, "6")])
    r2 = kit.receive(ok(admin_api.get(f"{API}/purchases/orders/{o['id']}")), [(0, "4")])
    uninv = ok(admin_api.get(f"{API}/purchases/receipts", params={"uninvoiced_only": "true"}))
    assert uninv["total"] == 2
    g = ok(
        admin_api.post(
            f"{API}/purchases/invoices/generate",
            json={"source_type": "receipt", "source_ids": [r1["id"], r2["id"]], "supplier_invoice_number": "F-A"},
        ),
        201,
    )
    assert [x["quantity"] for x in g["lines"]] == ["6.00", "4.00"] and all(
        x["receipt_line_id"] and x["order_line_id"] for x in g["lines"]
    )
    assert {x["type"] for x in g["related"]} == {"purchase_order", "purchase_receipt"}
    assert (
        ok(admin_api.get(f"{API}/purchases/receipts", params={"uninvoiced_only": "true"}))["total"] == 0
    )  # ya hay borrador
    again = admin_api.post(
        f"{API}/purchases/invoices/generate",
        json={"source_type": "receipt", "source_ids": [r1["id"]], "supplier_invoice_number": "F-B"},
    )
    assert again.status_code == 409 and again.json()["code"] == "NOTHING_TO_INVOICE"
    c = kit.confirm_invoice(g)
    # mismo numero de proveedor confirmado: aviso temprano al crear y garantizado al confirmar
    dup = admin_api.post(
        f"{API}/purchases/invoices",
        json={
            "partner_id": kit.supplier["id"],
            "supplier_invoice_number": " f-a ",
            "lines": [kit.line(kit.mon, "1", "1")],
        },
    )
    assert dup.status_code == 409 and dup.json()["code"] == "DUPLICATE_SUPPLIER_INVOICE"
    # otro proveedor puede repetir el numero
    other = ok(admin_api.post(f"{API}/suppliers", json={"name": "Otro proveedor"}), 201)
    okd = admin_api.post(
        f"{API}/purchases/invoices",
        json={"partner_id": other["id"], "supplier_invoice_number": "F-A", "lines": [kit.line(kit.mon, "1", "1")]},
    )
    assert okd.status_code == 201
    # dos borradores con el mismo numero: solo el primero se confirma; el fallo no consume numero
    a = ok(
        admin_api.post(
            f"{API}/purchases/invoices",
            json={
                "partner_id": kit.supplier["id"],
                "supplier_invoice_number": "F-Z",
                "lines": [kit.line(kit.mon, "1", "10")],
            },
        ),
        201,
    )
    b = ok(
        admin_api.post(
            f"{API}/purchases/invoices",
            json={
                "partner_id": kit.supplier["id"],
                "supplier_invoice_number": "F-Z",
                "lines": [kit.line(kit.mon, "1", "10")],
            },
        ),
        201,
    )
    ca = kit.confirm_invoice(a)
    rb = admin_api.post(f"{API}/purchases/invoices/{b['id']}/confirm", json={"version": b["version"]})
    assert rb.status_code == 409 and rb.json()["code"] == "DUPLICATE_SUPPLIER_INVOICE"
    assert (c["number"], ca["number"]) == (f"FP-{YEAR}-0001", f"FP-{YEAR}-0002")
    b2 = ok(
        admin_api.patch(
            f"{API}/purchases/invoices/{b['id']}", json={"version": b["version"], "supplier_invoice_number": "F-Y"}
        )
    )
    assert kit.confirm_invoice(b2)["number"] == f"FP-{YEAR}-0003"  # sin saltos


def test_factura_inmutable_al_confirmar_y_borrador_borrable(admin_api: Api, kit: Kit, db: Session) -> None:
    inv = ok(
        admin_api.post(
            f"{API}/purchases/invoices",
            json={
                "partner_id": kit.supplier["id"],
                "supplier_invoice_number": "F-9",
                "lines": [kit.line(kit.mon, "2", "10")],
            },
        ),
        201,
    )
    d = ok(
        admin_api.post(
            f"{API}/purchases/invoices",
            json={"partner_id": kit.supplier["id"], "supplier_invoice_number": "F-8", "lines": []},
        ),
        201,
    )
    assert admin_api.delete(f"{API}/purchases/invoices/{d['id']}").status_code == 204
    assert admin_api.get(f"{API}/purchases/invoices/{d['id']}").status_code == 404
    empty = ok(
        admin_api.post(
            f"{API}/purchases/invoices",
            json={"partner_id": kit.supplier["id"], "supplier_invoice_number": "F-7", "lines": []},
        ),
        201,
    )
    r = admin_api.post(f"{API}/purchases/invoices/{empty['id']}/confirm", json={"version": empty["version"]})
    assert r.status_code == 422 and r.json()["code"] == "EMPTY_INVOICE"
    c = kit.confirm_invoice(inv)
    assert admin_api.delete(f"{API}/purchases/invoices/{c['id']}").status_code == 409
    for body in ({"version": c["version"], "notes": "x"}, {"version": c["version"], "lines": []}):
        r = admin_api.patch(f"{API}/purchases/invoices/{c['id']}", json=body)
        assert r.status_code == 409 and r.json()["code"] == "INVOICE_IMMUTABLE"
    assert (
        admin_api.post(f"{API}/purchases/invoices/{c['id']}/confirm", json={"version": c["version"]}).status_code == 409
    )
    # la BD tambien lo impide (fn_invoice_header_guard / fn_child_guard)
    for sql in (
        "update supplier_invoices set amount_total = 1 where status = 'confirmed'",
        "update supplier_invoice_lines set quantity = 99",
        "delete from supplier_invoice_lines",
        "delete from supplier_invoices where status = 'confirmed'",
    ):
        with pytest.raises(DBAPIError) as e:
            db.execute(text(sql))
        assert getattr(e.value.orig, "sqlstate", None) in {"ERP11", "ERP12", "23001", "23514"}, sql
        db.rollback()


def test_anular_factura_sin_pagos_libera_lo_facturado(admin_api: Api, kit: Kit, db: Session) -> None:
    o = kit.order([kit.line(kit.lap, "5", "520")])
    kit.receive(o)
    c = kit.confirm_invoice(kit.invoice_from_order(o, "F-1"))
    assert ok(admin_api.get(f"{API}/purchases/orders/{o['id']}"))["invoice_status"] == "invoiced"
    assert (
        admin_api.post(
            f"{API}/purchases/invoices/{c['id']}/cancel", json={"version": c["version"], "reason": "x"}
        ).status_code
        == 422
    )
    x = ok(
        admin_api.post(
            f"{API}/purchases/invoices/{c['id']}/cancel", json={"version": c["version"], "reason": "Factura duplicada"}
        )
    )
    assert x["status"] == "cancelled" and x["cancel_reason"] == "Factura duplicada" and x["number"] == c["number"]
    assert ok(admin_api.get(f"{API}/purchases/orders/{o['id']}"))["invoice_status"] == "pending"
    again = admin_api.post(
        f"{API}/purchases/invoices/{c['id']}/cancel", json={"version": x["version"], "reason": "otra vez"}
    )
    assert again.status_code == 409 and again.json()["code"] == "INVALID_STATE_TRANSITION"
    # cancelada: se puede registrar de nuevo el mismo numero de proveedor y se vuelve a facturar
    c2 = kit.confirm_invoice(kit.invoice_from_order(o, "F-1"))
    assert c2["number"] == f"FP-{YEAR}-0002"
    ev = _events(db, "SupplierInvoiceCancelled")
    assert (
        len(ev) == 1
        and ev[0]["payload"]["reason"] == "Factura duplicada"
        and ev[0]["payload"]["amounts"]["document"]["total"] == c["totals"]["total"]
    )
    # el pago contra una factura anulada no es posible
    p = admin_api.post(
        f"{API}/treasury/payments",
        json={
            "direction": "outbound",
            "partner_id": kit.supplier["id"],
            "amount": "10",
            "payment_method_id": kit.method["id"],
            "allocations": [{"document_type": "supplier_invoice", "document_id": c["id"], "amount": "10"}],
        },
    )
    assert p.status_code == 409 and p.json()["code"] == "INVOICE_NOT_CONFIRMED"


def test_vencimientos_manuales_condicion_de_pago_y_vencida(admin_api: Api, kit: Kit) -> None:
    past = (TODAY_DATE - timedelta(days=40)).isoformat()
    inv = ok(
        admin_api.post(
            f"{API}/purchases/invoices",
            json={
                "partner_id": kit.supplier["id"],
                "supplier_invoice_number": "F-V",
                "date": past,
                "lines": [kit.line(kit.mon, "1", "100")],
                "due_dates_override": [
                    {"due_date": past, "amount": "50.00"},
                    {"due_date": (TODAY_DATE + timedelta(days=5)).isoformat(), "amount": "50.00"},
                ],
            },
        ),
        201,
    )
    bad = admin_api.post(f"{API}/purchases/invoices/{inv['id']}/confirm", json={"version": inv["version"]})
    assert bad.status_code == 422 and bad.json()["errors"][0]["code"] == "INSTALLMENTS_SUM_MISMATCH"
    fixed = ok(
        admin_api.patch(
            f"{API}/purchases/invoices/{inv['id']}",
            json={
                "version": inv["version"],
                "due_dates_override": [
                    {"due_date": past, "amount": "50.00"},
                    {"due_date": (TODAY_DATE + timedelta(days=5)).isoformat(), "amount": "71.00"},
                ],
            },
        )
    )
    assert len(fixed["installments"]) == 2
    c = kit.confirm_invoice(fixed)
    assert c["payment_status"] == "overdue" and c["due_date"] == (TODAY_DATE + timedelta(days=5)).isoformat()
    lst = ok(admin_api.get(f"{API}/purchases/invoices", params={"payment_status": "overdue"}))
    assert (
        lst["total"] == 1
        and lst["items"][0]["payment_status"] == "overdue"
        and lst["items"][0]["supplier_invoice_number"] == "F-V"
    )
    assert ok(admin_api.get(f"{API}/purchases/invoices", params={"payment_status": "pending"}))["total"] == 0
    # pagar el primer vencimiento deja de estar vencida
    ok(
        admin_api.post(
            f"{API}/treasury/payments",
            json={
                "direction": "outbound",
                "partner_id": kit.supplier["id"],
                "amount": "50.00",
                "payment_method_id": kit.method["id"],
                "allocations": [{"document_type": "supplier_invoice", "document_id": c["id"], "amount": "50.00"}],
            },
        ),
        201,
    )
    assert ok(admin_api.get(f"{API}/purchases/invoices/{c['id']}"))["payment_status"] == "partial"
    oi = ok(
        admin_api.get(f"{API}/treasury/open-items", params={"direction": "outbound", "partner_id": kit.supplier["id"]})
    )
    assert (
        oi[0]["residual"] == "71.00"
        and oi[0]["due_date"] == c["due_date"]
        and oi[0]["document"]["number"] == c["number"]
    )
    assert (
        ok(
            admin_api.get(
                f"{API}/treasury/open-items", params={"direction": "inbound", "partner_id": kit.supplier["id"]}
            )
        )
        == []
    )


def test_pago_validaciones(admin_api: Api, kit: Kit) -> None:
    c = kit.confirm_invoice(
        ok(
            admin_api.post(
                f"{API}/purchases/invoices",
                json={
                    "partner_id": kit.supplier["id"],
                    "supplier_invoice_number": "F-P",
                    "lines": [kit.line(kit.mon, "1", "100")],
                },
            ),
            201,
        )
    )  # total 121.00
    draft = ok(
        admin_api.post(
            f"{API}/purchases/invoices",
            json={
                "partner_id": kit.supplier["id"],
                "supplier_invoice_number": "F-D",
                "lines": [kit.line(kit.mon, "1", "1")],
            },
        ),
        201,
    )
    other = ok(admin_api.post(f"{API}/suppliers", json={"name": "Otro"}), 201)

    def attempt(**kw: object) -> object:
        body = {
            "direction": "outbound",
            "partner_id": kit.supplier["id"],
            "amount": "121.00",
            "payment_method_id": kit.method["id"],
            "allocations": [{"document_type": "supplier_invoice", "document_id": c["id"], "amount": "121.00"}],
        }
        body.update(kw)
        return admin_api.post(f"{API}/treasury/payments", json=body)

    r = attempt(amount="100.00")
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "ALLOCATION_SUM_MISMATCH"  # type: ignore[attr-defined]
    r = attempt(allocations=[])
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "ALLOCATION_SUM_MISMATCH"  # type: ignore[attr-defined]
    r = attempt(partner_id=other["id"])
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "PARTNER_MISMATCH"  # type: ignore[attr-defined]
    r = attempt(allocations=[{"document_type": "supplier_invoice", "document_id": draft["id"], "amount": "121.00"}])
    assert r.status_code == 409 and r.json()["code"] == "INVOICE_NOT_CONFIRMED"  # type: ignore[attr-defined]
    r = attempt(allocations=[{"document_type": "sales_invoice", "document_id": c["id"], "amount": "121.00"}])
    assert r.status_code == 422  # type: ignore[attr-defined]
    r = attempt(currency_code="USD")
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "CURRENCY_MISMATCH"  # type: ignore[attr-defined]
    r = attempt(direction="inbound")  # un proveedor (no cliente) no puede cobrarse
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "INVALID_REFERENCE"  # type: ignore[attr-defined]
    r = attempt(payment_method_id=rand_uuid())
    assert r.status_code == 422  # type: ignore[attr-defined]
    r = attempt(amount="0", allocations=[{"document_type": "supplier_invoice", "document_id": c["id"], "amount": "0"}])
    assert r.status_code == 422  # type: ignore[attr-defined]
    dup = attempt(
        amount="242.00",
        allocations=[{"document_type": "supplier_invoice", "document_id": c["id"], "amount": "121.00"}] * 2,
    )
    assert dup.status_code == 422 and dup.json()["errors"][0]["code"] == "DUPLICATE_ALLOCATION"  # type: ignore[attr-defined]
    assert attempt().status_code == 201  # type: ignore[attr-defined]
    lst = ok(
        admin_api.get(f"{API}/treasury/payments", params={"direction": "outbound", "amount_from": "100", "q": "PG-"})
    )
    assert lst["total"] == 1 and lst["items"][0]["payment_method"]["name"] == "Transferencia"
    assert admin_api.get(f"{API}/treasury/payments/export").status_code == 200
    assert admin_api.get(f"{API}/treasury/payments/{rand_uuid()}").status_code == 404


def test_documentos_relacionados(admin_api: Api, kit: Kit) -> None:
    o = kit.order([kit.line(kit.lap, "5", "520")])
    r = kit.receive(o)
    inv = kit.confirm_invoice(kit.invoice_from_order(o, "F-R"))
    rel_o = ok(admin_api.get(f"{API}/documents/purchase_order/{o['id']}/related"))
    assert rel_o["origin"] == [] and {x["type"] for x in rel_o["targets"]} == {"purchase_receipt", "supplier_invoice"}
    rel_r = ok(admin_api.get(f"{API}/documents/purchase_receipt/{r['id']}/related"))
    assert rel_r["origin"][0]["id"] == o["id"] and {x["type"] for x in rel_r["targets"]} == {
        "stock_move"
    }  # aun sin factura desde la recepcion
    rel_i = ok(admin_api.get(f"{API}/documents/supplier_invoice/{inv['id']}/related"))
    assert [x["type"] for x in rel_i["origin"]] == ["purchase_order"]
    assert admin_api.get(f"{API}/documents/purchase_order/{rand_uuid()}/related").status_code == 404
    assert admin_api.get(f"{API}/documents/bogus/{o['id']}/related").status_code == 422


# ---------------------------------------------------------------- permisos y aislamiento
def test_permisos_de_compras_por_rol(admin_api: Api, kit: Kit, db: Session, world: World) -> None:
    for email, role in (
        ("compras@a.test", "Compras"),
        ("almacen@a.test", "Almacén"),
        ("conta@a.test", "Contabilidad"),
        ("gerente@a.test", "Gerente"),
    ):
        user_with_role(db, world, email, role)

    def login(email: str) -> Api:
        c = Api(admin_api.app, base_url="http://testserver", raise_server_exceptions=False)
        c.login(email)
        return c

    compras, almacen, conta, ventas, gerente = (
        login("compras@a.test"),
        login("almacen@a.test"),
        login("conta@a.test"),
        login("ventas@a.test"),
        login("gerente@a.test"),
    )
    # Ventas no tiene acceso a compras ni a tesoreria de pagos
    for path in ("/purchases/orders", "/purchases/receipts", "/purchases/invoices"):
        assert ventas.get(f"{API}{path}").status_code == 403
    assert ventas.post(f"{API}/purchases/orders", json={}).status_code == 403
    # Compras crea y aprueba ordenes y facturas
    o = ok(
        compras.post(
            f"{API}/purchases/orders",
            json={
                "partner_id": kit.supplier["id"],
                "warehouse_id": kit.wh["id"],
                "lines": [kit.line(kit.lap, "5", "520")],
            },
        ),
        201,
    )
    o = ok(compras.post(f"{API}/purchases/orders/{o['id']}/confirm", json={"version": o["version"]}))
    # Almacen ve las ordenes (solo lectura) pero no las crea ni las confirma; si registra y valida recepciones
    assert almacen.get(f"{API}/purchases/orders/{o['id']}").status_code == 200
    assert almacen.post(f"{API}/purchases/orders", json={}).status_code == 403
    assert (
        almacen.post(f"{API}/purchases/orders/{o['id']}/cancel", json={"version": 1, "reason": "xxx"}).status_code
        == 403
    )
    assert (
        almacen.get(f"{API}/purchases/invoices").status_code == 200
        and almacen.post(f"{API}/purchases/invoices", json={}).status_code == 403
    )
    rc = ok(almacen.post(f"{API}/purchases/receipts", json={"order_id": o["id"]}), 201)
    assert (
        ok(almacen.post(f"{API}/purchases/receipts/{rc['id']}/validate", json={"version": rc["version"]}))["status"]
        == "validated"
    )
    # Gerente aprueba (purchasing.%) pero no registra pagos; Contabilidad solo lee compras y gestiona tesoreria
    assert (
        conta.get(f"{API}/purchases/orders").status_code == 200
        and conta.post(f"{API}/purchases/orders/{o['id']}/confirm", json={"version": 1}).status_code == 403
    )
    assert gerente.get(f"{API}/purchases/orders").status_code == 200
    inv = ok(
        compras.post(
            f"{API}/purchases/invoices/generate",
            json={"source_type": "order", "source_ids": [o["id"]], "supplier_invoice_number": "F-PERM"},
        ),
        201,
    )
    inv = ok(compras.post(f"{API}/purchases/invoices/{inv['id']}/confirm", json={"version": inv["version"]}))
    body = {
        "direction": "outbound",
        "partner_id": kit.supplier["id"],
        "amount": "100.00",
        "payment_method_id": kit.method["id"],
        "allocations": [{"document_type": "supplier_invoice", "document_id": inv["id"], "amount": "100.00"}],
    }
    assert gerente.post(f"{API}/treasury/payments", json=body).status_code == 403
    assert almacen.post(f"{API}/treasury/payments", json=body).status_code == 403
    assert (
        ventas.post(f"{API}/treasury/payments", json=body).status_code == 403
    )  # Ventas solo cobra (create_inbound), no paga
    pay = ok(compras.post(f"{API}/treasury/payments", json=body), 201)
    # Compras registra pagos pero no los anula; Contabilidad si
    assert (
        compras.post(
            f"{API}/treasury/payments/{pay['id']}/cancel", json={"version": pay["version"], "reason": "Error"}
        ).status_code
        == 403
    )
    assert (
        ok(
            conta.post(
                f"{API}/treasury/payments/{pay['id']}/cancel", json={"version": pay["version"], "reason": "Error"}
            )
        )["status"]
        == "cancelled"
    )
    assert compras.get(f"{API}/documents/purchase_order/{o['id']}/related").status_code == 200
    assert ventas.get(f"{API}/documents/purchase_order/{o['id']}/related").status_code == 403
    # Contabilidad no valida recepciones ni anula facturas
    assert (
        conta.post(f"{API}/purchases/invoices/{inv['id']}/cancel", json={"version": 1, "reason": "xxx"}).status_code
        == 403
    )


def test_aislamiento_entre_empresas_en_compras(admin_api: Api, kit: Kit, world: World) -> None:
    o = kit.order([kit.line(kit.lap, "5", "520")])
    r = kit.receive(o)
    inv = kit.confirm_invoice(kit.invoice_from_order(o, "F-ISO"))
    pay = ok(
        admin_api.post(
            f"{API}/treasury/payments",
            json={
                "direction": "outbound",
                "partner_id": kit.supplier["id"],
                "amount": "10.00",
                "payment_method_id": kit.method["id"],
                "allocations": [{"document_type": "supplier_invoice", "document_id": inv["id"], "amount": "10.00"}],
            },
        ),
        201,
    )
    ok(admin_api.post(f"{API}/auth/session/company", json={"company_id": str(world.company_b)}))
    for path in (
        f"/purchases/orders/{o['id']}",
        f"/purchases/receipts/{r['id']}",
        f"/purchases/invoices/{inv['id']}",
        f"/treasury/payments/{pay['id']}",
        f"/documents/purchase_order/{o['id']}/related",
    ):
        assert admin_api.get(f"{API}{path}").status_code == 404, path
    for path in ("/purchases/orders", "/purchases/receipts", "/purchases/invoices", "/treasury/payments"):
        assert ok(admin_api.get(f"{API}{path}"))["total"] == 0
    assert admin_api.post(f"{API}/purchases/orders/{o['id']}/confirm", json={"version": 1}).status_code == 404
    assert admin_api.post(f"{API}/purchases/receipts/{r['id']}/validate", json={"version": 1}).status_code == 404
    assert (
        admin_api.post(
            f"{API}/purchases/invoices/{inv['id']}/cancel", json={"version": 1, "reason": "intruso"}
        ).status_code
        == 404
    )
    assert (
        admin_api.post(
            f"{API}/treasury/payments/{pay['id']}/cancel", json={"version": 1, "reason": "intruso"}
        ).status_code
        == 404
    )
    # referencias cruzadas: la empresa B no puede pedir al proveedor ni al almacen de A
    x = admin_api.post(
        f"{API}/purchases/orders", json={"partner_id": kit.supplier["id"], "warehouse_id": kit.wh["id"], "lines": []}
    )
    assert x.status_code == 422
    y = admin_api.post(f"{API}/purchases/receipts", json={"order_id": o["id"]})
    assert y.status_code == 404
    z = admin_api.post(
        f"{API}/purchases/invoices/generate",
        json={"source_type": "order", "source_ids": [o["id"]], "supplier_invoice_number": "X"},
    )
    assert z.status_code == 404
    assert (
        ok(
            admin_api.get(
                f"{API}/treasury/open-items", params={"direction": "outbound", "partner_id": kit.supplier["id"]}
            )
        )
        == []
    )


def test_listados_filtros_y_orden_estable(admin_api: Api, kit: Kit) -> None:
    for i in range(3):
        kit.order([kit.line(kit.lap, str(i + 1), "10")], confirm=i > 0)
    lst = ok(admin_api.get(f"{API}/purchases/orders", params={"page_size": 2, "sort": "number"}))
    assert [x["number"] for x in lst["items"]] == [f"OC-{YEAR}-0001", f"OC-{YEAR}-0002"] and lst["total"] == 3
    assert ok(admin_api.get(f"{API}/purchases/orders", params={"status": "draft"}))["total"] == 1
    assert (
        ok(admin_api.get(f"{API}/purchases/orders", params={"total_from": "20", "total_to": "40"}))["total"] == 2
    )  # 2 x 10 = 20 y 3 x 10 = 30 (sin IVA en el total? con IVA)
    assert ok(admin_api.get(f"{API}/purchases/orders", params={"q": "tech"}))["total"] == 3
    assert ok(admin_api.get(f"{API}/purchases/orders", params={"q": "nadie"}))["total"] == 0
    assert admin_api.get(f"{API}/purchases/orders", params={"status": "raro"}).status_code == 422
    assert admin_api.get(f"{API}/purchases/orders", params={"sort": "partner_id"}).status_code == 400
    csv = admin_api.get(f"{API}/purchases/orders/export", params={"status": "confirmed"})
    assert csv.status_code == 200 and csv.text.count("OC-") == 2
    assert admin_api.get(f"{API}/purchases/invoices/export").status_code == 200
    assert (
        ok(
            admin_api.get(
                f"{API}/purchases/orders", params={"date_from": (date.today() + timedelta(days=30)).isoformat()}
            )
        )["total"]
        == 0
    )
    assert uuid.UUID(lst["items"][0]["id"])
