"""Helpers de test de la Fase B: datos maestros minimos, usuarios por rol y atajos de la API."""

import uuid
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from erp.modules.core.models import Membership, MembershipRole, User
from erp.shared.clock import utcnow
from erp.shared.passwords import hash_password
from tests.conftest import PASSWORD, Api, World

API = "/api/v1"
Json = dict[str, Any]


def ok(r: Any, status: int = 200) -> Json:
    assert r.status_code == status, f"{r.status_code}: {r.text}"
    return r.json()  # type: ignore[no-any-return]


def user_with_role(db: Session, world: World, email: str, role: str) -> None:
    u = User(email=email, name=email.split("@")[0], password_hash=hash_password(PASSWORD))
    db.add(u)
    db.flush()
    m = Membership(company_id=world.company_a, user_id=u.id, is_default=True, is_active=True)
    db.add(m)
    db.flush()
    db.add(MembershipRole(company_id=world.company_a, membership_id=m.id, role_id=world.roles_a[role].id))
    db.commit()


class Kit:
    """Maestros minimos de la empresa activa: unidad, IVA soportado, productos, proveedor, almacenes, pago."""

    def __init__(self, api: Api) -> None:
        self.api = api
        cat = ok(
            api.post(
                f"{API}/uom-categories",
                json={"name": "Unidad", "reference_uom": {"code": "UD", "name": "Unidad", "rounding": "1"}},
            ),
            201,
        )
        self.uom: Json = cat["uoms"][0]
        self.doc = ok(
            api.post(
                f"{API}/uoms",
                json={"category_id": cat["id"], "code": "DOC", "name": "Docena", "ratio": "12", "rounding": "1"},
            ),
            201,
        )
        self.tax = ok(
            api.post(f"{API}/taxes", json={"name": "IVA soportado 21%", "rate": "21", "scope": "purchase"}), 201
        )
        self.stax = ok(api.post(f"{API}/taxes", json={"name": "IVA 21%", "rate": "21", "scope": "sale"}), 201)
        self.term = ok(
            api.post(f"{API}/payment-terms", json={"name": "30 dias", "lines": [{"percent": "100", "days": 30}]}), 201
        )
        self.method = ok(
            api.post(f"{API}/payment-methods", json={"name": "Transferencia", "code": "TRF", "kind": "transfer"}), 201
        )
        self.lap = self.product("LAP-001", "Portatil 14", "520")
        self.mon = self.product("MON-001", "Monitor 24", "105")
        self.srv = self.product("SRV-001", "Servicio", "0", type_="service")
        self.supplier = ok(
            api.post(
                f"{API}/suppliers",
                json={
                    "name": "Distribuciones Tech",
                    "supplier_payment_term_id": self.term["id"],
                    "addresses": [
                        {
                            "type": "billing",
                            "street": "Calle 1",
                            "city": "Madrid",
                            "country_code": "ES",
                            "is_default": True,
                        }
                    ],
                },
            ),
            201,
        )
        self.customer = ok(
            api.post(
                f"{API}/customers",
                json={
                    "name": "Oficinas Mediterraneo",
                    "customer_payment_term_id": self.term["id"],
                    "addresses": [
                        {
                            "type": "billing",
                            "street": "Calle 2",
                            "city": "Valencia",
                            "country_code": "ES",
                            "is_default": True,
                        }
                    ],
                },
            ),
            201,
        )
        self.wh = ok(api.post(f"{API}/inventory/warehouses", json={"code": "CEN", "name": "Central"}), 201)
        self.wh2 = ok(api.post(f"{API}/inventory/warehouses", json={"code": "TIE", "name": "Tienda"}), 201)

    def product(self, sku: str, name: str, cost: str, type_: str = "storable") -> Json:
        return ok(
            self.api.post(
                f"{API}/products",
                json={
                    "sku": sku,
                    "name": name,
                    "type": type_,
                    "uom_id": self.uom["id"],
                    "sale_price": "999",
                    "standard_cost": cost,
                    "purchase_tax_ids": [self.tax["id"]],
                    "sale_tax_ids": [self.stax["id"]],
                },
            ),
            201,
        )

    def line(self, product: Json, qty: str, price: str, **extra: Any) -> Json:
        return {"product_id": product["id"], "quantity": qty, "unit_price": price, **extra}

    def order(self, lines: list[Json], *, confirm: bool = True, warehouse: Json | None = None, **extra: Any) -> Json:
        o = ok(
            self.api.post(
                f"{API}/purchases/orders",
                json={
                    "partner_id": self.supplier["id"],
                    "warehouse_id": (warehouse or self.wh)["id"],
                    "lines": lines,
                    **extra,
                },
            ),
            201,
        )
        if confirm:
            o = ok(self.api.post(f"{API}/purchases/orders/{o['id']}/confirm", json={"version": o["version"]}))
        return o

    def receive(self, order: Json, lines: list[tuple[int, str]] | None = None, *, validate: bool = True) -> Json:
        body: Json = {"order_id": order["id"]}
        if lines is not None:
            body["lines"] = [{"order_line_id": order["lines"][i]["id"], "quantity": q} for i, q in lines]
        r = ok(self.api.post(f"{API}/purchases/receipts", json=body), 201)
        if validate:
            r = ok(self.api.post(f"{API}/purchases/receipts/{r['id']}/validate", json={"version": r["version"]}))
        return r

    def invoice_from_order(self, order: Json, number: str, **extra: Any) -> Json:
        return ok(
            self.api.post(
                f"{API}/purchases/invoices/generate",
                json={"source_type": "order", "source_ids": [order["id"]], "supplier_invoice_number": number, **extra},
            ),
            201,
        )

    def confirm_invoice(self, inv: Json) -> Json:
        return ok(self.api.post(f"{API}/purchases/invoices/{inv['id']}/confirm", json={"version": inv["version"]}))

    def stock(self, product: Json, warehouse: Json | None = None) -> str:
        params = {"product_id": product["id"], **({"warehouse_id": warehouse["id"]} if warehouse else {})}
        items = ok(self.api.get(f"{API}/inventory/stock", params=params))["items"]
        return str(items[0]["on_hand"]) if items else "0.00"


def rand_uuid() -> str:
    return str(uuid.uuid4())


TODAY_DATE = utcnow().astimezone(ZoneInfo("Europe/Madrid")).date()  # zona horaria de la empresa de test
TODAY = TODAY_DATE.isoformat()


class SalesKit(Kit):
    """Atajos de ventas sobre los maestros de Kit."""

    def stock_up(self, product: Json, qty: str, cost: str = "100", warehouse: Json | None = None) -> None:
        self.receive(self.order([self.line(product, qty, cost)], warehouse=warehouse))

    def sline(self, product: Json, qty: str, price: str, **extra: Any) -> Json:
        return {"product_id": product["id"], "quantity": qty, "unit_price": price, **extra}

    def sorder(self, lines: list[Json], *, confirm: bool = True, **extra: Any) -> Json:
        o = ok(
            self.api.post(
                f"{API}/sales/orders",
                json={"partner_id": self.customer["id"], "warehouse_id": self.wh["id"], "lines": lines, **extra},
            ),
            201,
        )
        if confirm:
            o = ok(self.api.post(f"{API}/sales/orders/{o['id']}/confirm", json={"version": o["version"]}))
        return o

    def get_order(self, o: Json) -> Json:
        return ok(self.api.get(f"{API}/sales/orders/{o['id']}"))

    def deliver(self, order: Json, lines: list[tuple[int, str]] | None = None, *, validate: bool = True) -> Json:
        body: Json = {"order_id": order["id"]}
        if lines is not None:
            body["lines"] = [{"order_line_id": order["lines"][i]["id"], "quantity": q} for i, q in lines]
        d = ok(self.api.post(f"{API}/sales/deliveries", json=body), 201)
        if validate:
            d = ok(self.api.post(f"{API}/sales/deliveries/{d['id']}/validate", json={"version": d["version"]}))
        return d

    def invoice_from(self, source_type: str, ids: list[str], **extra: Any) -> list[Json]:
        return ok(
            self.api.post(
                f"{API}/sales/invoices/generate", json={"source_type": source_type, "source_ids": ids, **extra}
            ),
            201,
        )  # type: ignore[return-value]

    def confirm_sinvoice(self, inv: Json, **extra: Any) -> Json:
        return ok(self.api.post(f"{API}/sales/invoices/{inv['id']}/confirm", json={"version": inv["version"], **extra}))

    def collect(self, invoice: Json, amount: str, expect: int = 201) -> Json:
        r = self.api.post(
            f"{API}/treasury/payments",
            json={
                "direction": "inbound",
                "partner_id": invoice["partner_id"],
                "amount": amount,
                "payment_method_id": self.method["id"],
                "allocations": [{"document_type": "sales_invoice", "document_id": invoice["id"], "amount": amount}],
            },
        )
        assert r.status_code == expect, r.text
        return r.json()  # type: ignore[no-any-return]
