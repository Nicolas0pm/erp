"""Revision de codigo R1-R9: cada arreglo con un test que reproduce el fallo."""

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from erp.modules.core.models import Company
from erp.modules.inventory.public import MoveSpec, record_move
from erp.shared.context import RequestContext, set_ctx
from erp.shared.errors import AppError
from tests.conftest import Api
from tests.factories import API, TODAY_DATE, Json, SalesKit, ok


@pytest.fixture
def kit(admin_api: Api) -> SalesKit:
    return SalesKit(admin_api)


def _line_body(ln: Json, **over: Any) -> Json:
    base = {
        k: ln[k]
        for k in ("id", "product_id", "description", "quantity", "uom_id", "unit_price", "discount_percent", "tax_ids")
    }
    return {**base, **over}


def _confirmed_service_invoice(kit: SalesKit, price: str = "100", qty: str = "4", discount: str = "0") -> Json:
    inv = ok(
        kit.api.post(
            f"{API}/sales/invoices",
            json={
                "partner_id": kit.customer["id"],
                "lines": [kit.sline(kit.srv, qty, price, discount_percent=discount)],
            },
        ),
        201,
    )
    return kit.confirm_sinvoice(inv)


def _credit_note(kit: SalesKit, inv: Json, qty: str = "1", **extra: Any) -> Json:
    line = {"invoice_line_id": inv["lines"][0]["id"], "quantity": qty, **extra}
    return ok(
        kit.api.post(
            f"{API}/sales/invoices/{inv['id']}/credit-note",
            json={"reason": "Devolucion", "mode": "partial", "lines": [line]},
        ),
        201,
    )


# ------------------------------------------------------------------ R1
def test_r1_rectificativa_no_puede_abonar_mas_precio_que_el_facturado(kit: SalesKit) -> None:
    inv = _confirmed_service_invoice(kit)
    r = kit.api.post(
        f"{API}/sales/invoices/{inv['id']}/credit-note",
        json={
            "reason": "Motivo de prueba",
            "mode": "partial",
            "lines": [{"invoice_line_id": inv["lines"][0]["id"], "quantity": "1", "unit_price": "100000"}],
        },
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "CREDIT_EXCEEDS_INVOICED"
    # un precio inferior si se admite (abono parcial de precio)
    cn = _credit_note(kit, inv, "1", unit_price="40")
    assert cn["totals"]["subtotal"] == "40.00"


def test_r1_no_se_cambian_precio_descuento_impuestos_ni_producto_al_editar_el_borrador(kit: SalesKit) -> None:
    inv = _confirmed_service_invoice(kit, discount="10")
    cn = _credit_note(kit, inv, "2")
    ln = cn["lines"][0]
    url = f"{API}/sales/invoices/{cn['id']}"

    def patch(**over: Any) -> Any:
        return kit.api.patch(url, json={"version": cn["version"], "lines": [_line_body(ln, **over)]})

    for over, field in (
        ({"unit_price": "100000"}, "unit_price"),
        ({"discount_percent": "0"}, "discount_percent"),
        ({"tax_ids": []}, "tax_ids"),
        ({"product_id": kit.lap["id"], "tax_ids": ln["tax_ids"]}, "product_id"),
    ):
        r = patch(**over)
        assert r.status_code == 422, over
        err = r.json()["errors"][0]
        assert err["field"] == f"lines[0].{field}", (over, err)
    # una linea nueva (sin origen) tampoco
    r = kit.api.patch(
        url,
        json={"version": cn["version"], "lines": [_line_body(ln), kit.sline(kit.srv, "1", "1")]},
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "CREDIT_LINE_WITHOUT_ORIGIN"
    # cambiar la cantidad si, y bajar el precio tambien
    good = patch(quantity="1", unit_price="50")
    assert good.status_code == 200 and good.json()["lines"][0]["quantity"] == "1.00"
    assert good.json()["lines"][0]["rectified_line_id"] == inv["lines"][0]["id"]


def test_r1_fecha_de_la_rectificativa_no_anterior_a_la_original(kit: SalesKit) -> None:
    inv = _confirmed_service_invoice(kit)
    cn = _credit_note(kit, inv)
    r = kit.api.patch(
        f"{API}/sales/invoices/{cn['id']}",
        json={"version": cn["version"], "date": (TODAY_DATE - timedelta(days=1)).isoformat()},
    )
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "CREDIT_DATE_BEFORE_ORIGINAL"


# ------------------------------------------------------------------ R2
def _raising_app(admin_api: Api, exc: Exception) -> Api:
    from tests.conftest import make_api

    @admin_api.app.get("/api/v1/_boom")  # type: ignore[untyped-decorator]
    def boom() -> None:
        raise exc

    return make_api(admin_api.app)


def test_r2_stale_data_error_es_409_version_conflict(admin_api: Api) -> None:
    from sqlalchemy.orm.exc import StaleDataError

    r = _raising_app(admin_api, StaleDataError("UPDATE ... 0 filas")).get("/api/v1/_boom")
    assert r.status_code == 409 and r.json()["code"] == "VERSION_CONFLICT"


@pytest.mark.parametrize("state", ["40P01", "40001"])
def test_r2_interbloqueo_y_serializacion_son_409_con_retry_after(admin_api: Api, state: str) -> None:
    from sqlalchemy.exc import OperationalError

    class Orig(Exception):
        sqlstate = state

    r = _raising_app(admin_api, OperationalError("select 1", {}, Orig("deadlock detected"))).get("/api/v1/_boom")
    assert r.status_code == 409 and r.json()["code"] == "CONCURRENT_MODIFICATION" and r.headers["retry-after"] == "1"
    assert "select 1" not in r.text  # sin SQL ni trazas al cliente


def test_r2_errores_erp30_erp31_de_stock_son_422(admin_api: Api, kit: SalesKit, db: Session) -> None:
    cid = db.execute(select(Company.id).where(Company.legal_name == "Empresa A S.L.")).scalar_one()
    set_ctx(db, RequestContext(company_id=cid))

    def spec(product: str, qty: str) -> MoveSpec:
        return MoveSpec(
            product_id=uuid.UUID(product),
            warehouse_id=uuid.UUID(kit.wh["id"]),
            move_type="adjustment_in",
            quantity=Decimal(qty),
            unit_cost=Decimal(1),
            move_date=date.today(),
            source_type="inventory_adjustment",
            source_id=uuid.uuid4(),
        )

    with pytest.raises(AppError) as e0:
        record_move(db, spec(kit.lap["id"], "0"))
    assert e0.value.status == 422 and e0.value.errors[0].field == "quantity"  # type: ignore[index]
    with pytest.raises(AppError) as e1:
        record_move(db, spec(str(uuid.uuid4()), "1"))
    assert e1.value.status == 422 and e1.value.errors[0].code == "INVALID_REFERENCE"  # type: ignore[index]


# ------------------------------------------------------------------ R3
def test_r3_entregar_desde_otro_almacen_no_deja_reserva_huerfana(kit: SalesKit, db: Session) -> None:
    from sqlalchemy import text

    kit.stock_up(kit.lap, "5", "500")  # CEN
    kit.stock_up(kit.lap, "5", "500", warehouse=kit.wh2)  # TIE
    o = kit.sorder([kit.sline(kit.lap, "3", "749")])  # reserva 3 en CEN
    assert o["lines"][0]["qty_reserved"] == "3.00"
    d = ok(kit.api.post(f"{API}/sales/deliveries", json={"order_id": o["id"], "warehouse_id": kit.wh2["id"]}), 201)
    ok(kit.api.post(f"{API}/sales/deliveries/{d['id']}/validate", json={"version": d["version"]}))
    rows = ok(kit.api.get(f"{API}/inventory/stock", params={"product_id": kit.lap["id"]}))["items"]
    assert {r["warehouse"]["code"]: r["reserved"] for r in rows} == {"CEN": "0.00", "TIE": "0.00"}
    assert kit.get_order(o)["lines"][0]["qty_reserved"] == "0.00"
    assert db.execute(text("select count(*) from v_reservation_integrity")).scalar_one() == 0


def test_r3_entrega_total_libera_lo_que_sobre_de_la_reserva(kit: SalesKit, db: Session) -> None:
    kit.stock_up(kit.lap, "5", "500")
    o = kit.sorder([kit.sline(kit.lap, "2", "749")])
    kit.deliver(o)
    row = ok(kit.api.get(f"{API}/inventory/stock", params={"product_id": kit.lap["id"]}))["items"][0]
    assert row["reserved"] == "0.00" and row["on_hand"] == "3.00"


# ------------------------------------------------------------------ R4
def _sql_log(conn: Any) -> list[str]:
    from sqlalchemy import event

    log: list[str] = []
    event.listen(conn, "before_cursor_execute", lambda c, cur, stmt, *a: log.append(stmt))
    return log


def test_r4_anular_y_cerrar_pedidos_bloquean_la_fila(kit: SalesKit, conn: Any) -> None:
    kit.stock_up(kit.lap, "5", "500")
    po = kit.order([kit.line(kit.lap, "1", "100")])
    so = kit.sorder([kit.sline(kit.lap, "1", "749")])
    po2 = kit.order([kit.line(kit.lap, "1", "100")])
    log = _sql_log(conn)
    for url, o in (
        (f"{API}/sales/orders/{so['id']}/cancel", so),
        (f"{API}/purchases/orders/{po2['id']}/cancel", po2),
        (f"{API}/purchases/orders/{po['id']}/close", po),
    ):
        log.clear()
        r = kit.api.post(url, json={"version": o["version"], "reason": "Motivo de prueba"})
        assert r.status_code == 200, r.text
        first_order_select = next(s for s in log if "FROM sales_orders" in s or "FROM purchase_orders" in s)
        assert "FOR UPDATE" in first_order_select, url


# ------------------------------------------------------------------ R5
def test_r5_anular_un_cobro_tras_abonar_la_factura_compensa_el_abono(kit: SalesKit) -> None:
    inv = _confirmed_service_invoice(kit, price="100", qty="2")  # total 242,00
    pay = kit.collect(inv, inv["totals"]["total"])
    cn = ok(
        kit.api.post(
            f"{API}/sales/invoices/{inv['id']}/credit-note", json={"reason": "Servicio no prestado", "mode": "full"}
        ),
        201,
    )
    cn = kit.confirm_sinvoice(cn)
    assert cn["amount_residual"] == "242.00"  # factura ya cobrada: el abono queda a favor del cliente
    ok(
        kit.api.post(
            f"{API}/treasury/payments/{pay['id']}/cancel", json={"version": pay["version"], "reason": "Cobro erroneo"}
        )
    )
    after = ok(kit.api.get(f"{API}/sales/invoices/{inv['id']}"))
    cn_after = ok(kit.api.get(f"{API}/sales/invoices/{cn['id']}"))
    assert after["amount_residual"] == "0.00" and after["payment_status"] == "paid"
    assert after["amount_credited"] == "242.00"
    assert cn_after["amount_residual"] == "0.00" and cn_after["payment_status"] == "paid"


# ------------------------------------------------------------------ R6
def test_r6_facturar_desde_albaran_bloquea_las_lineas_de_albaran(kit: SalesKit, conn: Any) -> None:
    kit.stock_up(kit.lap, "5", "500")
    o = kit.sorder([kit.sline(kit.lap, "2", "749")])
    d = kit.deliver(o)
    (inv,) = kit.invoice_from("delivery", [d["id"]])
    log = _sql_log(conn)
    kit.confirm_sinvoice(inv)
    locks = [s for s in log if "FROM sales_delivery_lines" in s and "FOR UPDATE" in s]
    assert locks and "ORDER BY sales_delivery_lines.id" in locks[0]


# ------------------------------------------------------------------ R7
def test_r7_kpi_vencido_del_dashboard_suma_solo_los_vencimientos_vencidos(kit: SalesKit) -> None:
    from erp.shared import clock
    from erp.shared.clock import utcnow

    term = ok(
        kit.api.post(
            f"{API}/payment-terms",
            json={"name": "50/50", "lines": [{"percent": "50", "days": 10}, {"percent": "50", "days": 60}]},
        ),
        201,
    )
    inv = ok(
        kit.api.post(
            f"{API}/sales/invoices",
            json={
                "partner_id": kit.customer["id"],
                "payment_term_id": term["id"],
                "lines": [kit.sline(kit.srv, "2", "100")],
            },
        ),
        201,
    )
    kit.confirm_sinvoice(inv)  # total 242,00 -> 121 a 10 dias y 121 a 60
    base = utcnow()
    clock.set_clock(lambda: base + timedelta(days=20))
    kit.api.login("admin@a.test")
    kpis = {k["key"]: k for k in ok(kit.api.get(f"{API}/dashboard"))["kpis"]}
    assert kpis["overdue_receivables"]["value"] == "121.00"  # no los 242,00 de la factura entera


# ------------------------------------------------------------------ R8: contenido de domain_events
def _events(db: Session, event_type: str) -> list[dict[str, Any]]:
    from sqlalchemy import text

    rows = db.execute(
        text(
            "select payload, aggregate_id, aggregate_type, schema_version from domain_events "
            "where event_type = :t order by occurred_at, id"
        ),
        {"t": event_type},
    ).all()
    return [
        {"payload": r.payload, "aggregate_id": r.aggregate_id, "type": r.aggregate_type, "v": r.schema_version}
        for r in rows
    ]


def test_r8_eventos_de_cobro_anulacion_y_abono(kit: SalesKit, db: Session) -> None:
    inv = _confirmed_service_invoice(kit, price="100", qty="2")  # 242,00
    pay = kit.collect(inv, "100.00")
    (posted,) = _events(db, "PaymentPosted")
    p = posted["payload"]
    assert posted["type"] == "payment" and posted["v"] == 1 and str(posted["aggregate_id"]) == pay["id"]
    assert p["direction"] == "inbound" and p["amount"] == "100.00" and p["amount_base"] == "100.00"
    assert p["partner"]["id"] == kit.customer["id"] and p["payment_method"]["kind"] == "transfer"
    assert p["allocations"] == [
        {
            "document_type": "sales_invoice",
            "document_id": inv["id"],
            "number": inv["number"],
            "supplier_invoice_number": None,
            "amount": "100.00",
        }
    ]
    ok(kit.api.post(f"{API}/treasury/payments/{pay['id']}/cancel", json={"version": pay["version"], "reason": "Error"}))
    (cancelled,) = _events(db, "PaymentCancelled")
    assert cancelled["payload"]["reason"] == "Error" and cancelled["payload"]["allocations"] == p["allocations"]
    assert cancelled["payload"]["cancelled_at"]
    # abono parcial de la factura: el evento lleva el importe, la factura rectificada y las lineas de origen
    cn = kit.confirm_sinvoice(_credit_note(kit, inv, "1"))
    (ev,) = _events(db, "SalesCreditNoteConfirmed")
    pl = ev["payload"]
    assert ev["type"] == "sales_invoice" and str(ev["aggregate_id"]) == cn["id"] and ev["v"] == 1
    assert pl["type"] == "credit_note" and pl["number"] == cn["number"] and pl["reason"] == "Devolucion"
    assert pl["rectified_invoice"] == {"id": inv["id"], "number": inv["number"]}
    assert pl["amounts"]["document"] == {"net": "100.00", "tax": "21.00", "total": "121.00"}
    assert pl["installments"] == [] and pl["lines"][0]["rectified_line_id"] == inv["lines"][0]["id"]
    assert pl["tax_breakdown"][0]["base"] == "100.00" and pl["tax_breakdown"][0]["amount"] == "21.00"


def test_r8_evento_de_movimiento_de_stock_en_la_entrega(kit: SalesKit, db: Session) -> None:
    kit.stock_up(kit.lap, "5", "500")
    o = kit.sorder([kit.sline(kit.lap, "2", "749")])
    d = kit.deliver(o)
    outs = [e for e in _events(db, "StockMoveRecorded") if e["payload"]["move_type"] == "sale_out"]
    assert len(outs) == 1
    pl = outs[0]["payload"]
    assert pl["direction"] == -1 and pl["quantity"] == "2.00" and pl["unit_cost"] == "500.00"
    assert pl["total_value"] == "1000.00" and pl["product"]["sku"] == "LAP-001" and pl["warehouse"]["code"] == "CEN"
    assert pl["source"]["type"] == "sales_delivery" and pl["source"]["id"] == d["id"]


# ------------------------------------------------------------------ R9 / B4
def test_b4_record_moves_carga_productos_y_almacenes_una_vez_por_lote(kit: SalesKit, db: Session, conn: Any) -> None:
    from erp.modules.inventory.public import record_moves

    cid = db.execute(select(Company.id).where(Company.legal_name == "Empresa A S.L.")).scalar_one()
    set_ctx(db, RequestContext(company_id=cid))
    products = [kit.lap, kit.mon, kit.product("TAB-001", "Tablet", "100")]
    sid = uuid.uuid4()
    specs = [
        MoveSpec(
            product_id=uuid.UUID(p["id"]),
            warehouse_id=uuid.UUID(kit.wh["id"]),
            move_type="adjustment_in",
            quantity=Decimal(1),
            unit_cost=Decimal(1),
            move_date=date.today(),
            source_type="inventory_adjustment",
            source_id=sid,
        )
        for p in products
    ]
    log = _sql_log(conn)
    record_moves(db, specs)
    assert sum("FROM products" in s for s in log) == 1
    assert sum("FROM warehouses" in s for s in log) == 1


# ------------------------------------------------------------------ R9 / B3
def test_b3_pedido_solo_de_servicios_cuenta_como_entregado_y_no_es_pendiente(kit: SalesKit) -> None:
    """Decision: los servicios no se entregan, asi que un pedido solo de servicios nace 'delivered' (docs/03 §sales)."""
    o = kit.sorder([kit.sline(kit.srv, "3", "50")])
    assert o["status"] == "confirmed" and o["delivery_status"] == "delivered" and o["invoice_status"] == "pending"
    kpis = {k["key"]: k for k in ok(kit.api.get(f"{API}/dashboard"))["kpis"]}
    assert kpis["orders_pending_delivery"]["value"] == "0.00"
