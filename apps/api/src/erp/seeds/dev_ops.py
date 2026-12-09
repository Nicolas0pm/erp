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
        if call("GET", "/purchases/orders?page_size=1")["total"]:
            log.info("seed_dev_ops_skipped", reason="ya hay ordenes de compra")
            return False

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
        log.info("seed_dev_ops_done")
        return True
