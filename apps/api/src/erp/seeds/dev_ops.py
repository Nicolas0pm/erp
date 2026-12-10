"""Datos demo de OPERACIONES (inventario y compras) para desarrollo.

Se generan llamando a la propia API en proceso (TestClient) con el usuario admin demo, de modo que pasan por las mismas
reglas de negocio que en uso real (numeracion, coste medio, eventos, pagos). Idempotente: si ya hay ordenes de compra,
no hace nada. Caso del seed de BD: LAP-001 12 a 520, salen 5, entran 10 a 535 => coste medio 528.823529 y saldo 17.
"""

from datetime import timedelta
from typing import Any

import structlog

from erp.shared.clock import utcnow

log = structlog.get_logger()
API = "/api/v1"


def seed_operations(password: str) -> bool:
    from fastapi.testclient import TestClient

    from erp.main import create_app

    with TestClient(create_app(), base_url="http://testserver") as c:

        def call(method: str, path: str, body: dict[str, Any] | None = None, expect: int = 200) -> Any:
            r = c.request(method, f"{API}{path}", json=body)
            assert r.status_code == expect, f"seed-dev ops {method} {path}: {r.status_code} {r.text}"
            return r.json()

        call("POST", "/auth/login", {"email": "admin@demo.erp.local", "password": password})
        c.headers["X-CSRF-Token"] = c.cookies.get("erp_csrf") or ""
        did_purchases = not call("GET", "/purchases/orders?page_size=1")["total"]
        did_sales = not call("GET", "/sales/orders?page_size=1")["total"]
        if not (did_purchases or did_sales):
            log.info("seed_dev_ops_skipped", reason="ya hay ordenes de compra y de venta")
            return False

        if did_purchases:
            _purchases(call)
        if did_sales:
            _sales(call)
        log.info("seed_dev_ops_done", purchases=did_purchases, sales=did_sales)
        return True


def _purchases(call: Any) -> None:
    if True:
        prod = {p["sku"]: p for p in call("GET", "/products?page_size=100")["items"]}
        sup = {s["code"]: s for s in call("GET", "/suppliers?page_size=100")["items"]}
        wh = {w["code"]: w for w in call("GET", "/inventory/warehouses")}
        method = next(m for m in call("GET", "/payment-methods") if m["code"] == "TRF")
        today = utcnow().date()
        early = max(today - timedelta(days=45), today.replace(month=1, day=1)).isoformat()

        def order(
            supplier: str,
            warehouse: str,
            lines: list[tuple[str, str, str]],
            when: str | None = None,
            confirm: bool = True,
        ) -> Any:
            body: dict[str, Any] = {
                "partner_id": sup[supplier]["id"], "warehouse_id": wh[warehouse]["id"],
                "lines": [{"product_id": prod[s]["id"], "quantity": q, "unit_price": pr} for s, q, pr in lines],
            }  # fmt: skip
            if when:
                body["date"] = when
            o = call("POST", "/purchases/orders", body, 201)
            return call("POST", f"/purchases/orders/{o['id']}/confirm", {"version": o["version"]}) if confirm else o

        def receive(o: Any, qty: dict[int, str] | None = None, when: str | None = None) -> None:
            body: dict[str, Any] = {"order_id": o["id"]}
            if when:
                body["date"] = when
            if qty:
                body["lines"] = [{"order_line_id": o["lines"][i]["id"], "quantity": q} for i, q in qty.items()]
            r = call("POST", "/purchases/receipts", body, 201)
            call("POST", f"/purchases/receipts/{r['id']}/validate", {"version": r["version"]})

        po1 = order(
            "P-00001", "CEN", [("LAP-001", "12", "520"), ("MON-001", "30", "105"), ("TEC-001", "50", "28")], early
        )
        receive(po1, when=early)
        adj = call("POST", "/inventory/adjustments", {
            "warehouse_id": wh["CEN"]["id"], "reason": "Salida por rotura en almacen", "date": early,
            "lines": [{"product_id": prod["LAP-001"]["id"], "quantity_delta": "-5"}],
        }, 201)  # fmt: skip
        call("POST", f"/inventory/adjustments/{adj['id']}/confirm", {"version": adj["version"]})
        po2 = order("P-00001", "CEN", [("LAP-001", "10", "535")], early)
        receive(po2, when=early)
        po3 = order("P-00002", "CEN", [("PAP-A4", "100", "15")], early)
        receive(po3, {0: "60"}, when=early)  # recibida parcial
        order("P-00002", "TIE", [("RAT-001", "40", "9.5")], confirm=False)  # borrador
        order("P-00001", "TIE", [("MON-001", "10", "105")])  # confirmada, pendiente de recibir

        def invoice(o: Any, number: str, **extra: Any) -> Any:
            inv = call("POST", "/purchases/invoices/generate", {
                "source_type": "order", "source_ids": [o["id"]], "supplier_invoice_number": number, "date": early, **extra,
            }, 201)  # fmt: skip
            return call("POST", f"/purchases/invoices/{inv['id']}/confirm", {"version": inv["version"]})

        f1 = invoice(po1, "DT-2026-0101")
        call("POST", "/treasury/payments", {
            "direction": "outbound", "partner_id": sup["P-00001"]["id"], "date": today.isoformat(), "amount": "2000.00",
            "payment_method_id": method["id"], "reference": "TRF anticipo",
            "allocations": [{"document_type": "supplier_invoice", "document_id": f1["id"], "amount": "2000.00"}],
        }, 201)  # fmt: skip
        invoice(po2, "DT-2026-0102")  # sin pagar y vencida (30 dias desde `early`)
        invoice(po3, "PM-5521")
        draft = call("POST", "/inventory/adjustments", {
            "warehouse_id": wh["TIE"]["id"], "reason": "Alta de stock inicial de tienda",
            "lines": [{"product_id": prod["RAT-001"]["id"], "quantity_delta": "25"}],
        }, 201)  # fmt: skip
        assert draft["status"] == "draft"  # queda pendiente de aprobar (Gerente)


def _sales(call: Any) -> None:
    """Ventas demo: presupuestos, pedidos con reserva, entrega, facturas, rectificativa y cobro parcial.
    Los importes reproducen db/seed.sql: C-00001 debe 2399.02 (31-60 dias) y C-00002 580.80 (1-30 dias)."""
    today = utcnow().date()
    jan1 = today.replace(month=1, day=1)
    prod = {p["sku"]: p for p in call("GET", "/products?page_size=100")["items"]}
    cust = {c["code"]: c for c in call("GET", "/customers?page_size=100")["items"]}
    wh = {w["code"]: w for w in call("GET", "/inventory/warehouses")}
    method = next(m for m in call("GET", "/payment-methods") if m["code"] == "TRF")

    def line(sku: str, qty: str, price: str) -> dict[str, Any]:
        return {"product_id": prod[sku]["id"], "quantity": qty, "unit_price": price}

    def order(code: str, lines: list[dict[str, Any]], when: str | None = None, confirm: bool = True) -> Any:
        body: dict[str, Any] = {"partner_id": cust[code]["id"], "warehouse_id": wh["CEN"]["id"], "lines": lines}
        if when:
            body["date"] = when
        o = call("POST", "/sales/orders", body, 201)
        return call("POST", f"/sales/orders/{o['id']}/confirm", {"version": o["version"]}) if confirm else o

    d_inv1 = max(today - timedelta(days=75), jan1).isoformat()
    d_inv2 = max(today - timedelta(days=35), jan1).isoformat()
    d_cn = max(today - timedelta(days=30), jan1).isoformat()
    # factura 1 (C-00001): 5 portatiles + 3 monitores + 4 horas = 5399.02; cobrados 3000
    o1 = order(
        "C-00001", [line("LAP-001", "5", "749"), line("MON-001", "3", "159"), line("SRV-INS", "4", "60")], d_inv1
    )
    d = call("POST", "/sales/deliveries", {"order_id": o1["id"], "date": d_inv1}, 201)
    call("POST", f"/sales/deliveries/{d['id']}/validate", {"version": d["version"]})
    (i1,) = call(
        "POST",
        "/sales/invoices/generate",
        {"source_type": "order", "source_ids": [o1["id"]], "date": d_inv1, "invoice_policy": "ordered"},
        201,
    )
    i1 = call("POST", f"/sales/invoices/{i1['id']}/confirm", {"version": i1["version"]})
    call("POST", "/treasury/payments", {
        "direction": "inbound", "partner_id": cust["C-00001"]["id"], "date": today.isoformat(), "amount": "3000.00",
        "payment_method_id": method["id"], "reference": "TRF cobro parcial",
        "allocations": [{"document_type": "sales_invoice", "document_id": i1["id"], "amount": "3000.00"}],
    }, 201)  # fmt: skip
    # factura 2 (C-00002): 10 horas = 726.00; abono de 2 horas (145.20) => pendiente 580.80
    i2 = call(
        "POST",
        "/sales/invoices",
        {"partner_id": cust["C-00002"]["id"], "date": d_inv2, "lines": [line("SRV-INS", "10", "60")]},
        201,
    )
    i2 = call("POST", f"/sales/invoices/{i2['id']}/confirm", {"version": i2["version"]})
    cn = call("POST", f"/sales/invoices/{i2['id']}/credit-note", {
        "reason": "Dos horas de servicio facturadas de mas", "mode": "partial",
        "lines": [{"invoice_line_id": i2["lines"][0]["id"], "quantity": "2"}],
    }, 201)  # fmt: skip
    cn = call("PATCH", f"/sales/invoices/{cn['id']}", {"version": cn["version"], "date": d_cn})
    call("POST", f"/sales/invoices/{cn['id']}/confirm", {"version": cn["version"]})
    # borrador de factura para C-00003 (contado)
    call(
        "POST", "/sales/invoices", {"partner_id": cust["C-00003"]["id"], "lines": [line("TEC-001", "2", "49.90")]}, 201
    )
    # presupuestos: uno enviado, otro aceptado y convertido en pedido confirmado (reserva 2 monitores)
    valid = (today + timedelta(days=15)).isoformat()
    q1 = call(
        "POST",
        "/sales/quotes",
        {"partner_id": cust["C-00002"]["id"], "valid_until": valid, "lines": [line("MON-001", "4", "159")]},
        201,
    )
    call("POST", f"/sales/quotes/{q1['id']}/send", {"version": q1["version"]})
    q2 = call(
        "POST",
        "/sales/quotes",
        {
            "partner_id": cust["C-00001"]["id"],
            "valid_until": valid,
            "lines": [line("MON-001", "2", "159"), line("RAT-001", "5", "19.9")],
        },
        201,
    )
    q2 = call("POST", f"/sales/quotes/{q2['id']}/send", {"version": q2["version"]})
    q2 = call("POST", f"/sales/quotes/{q2['id']}/accept", {"version": q2["version"]})
    call(
        "POST",
        f"/sales/quotes/{q2['id']}/convert-to-order",
        {"version": q2["version"], "warehouse_id": wh["CEN"]["id"]},
        201,
    )
    order("C-00003", [line("TEC-001", "3", "49.9")], confirm=False)  # pedido en borrador
