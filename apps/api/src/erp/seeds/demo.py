"""Empresa demo "Vivero Los Andes S.A.S." (COP, Bogota) con ~6 meses de historia, generada con la propia API en proceso.

Todo pasa por las mismas reglas de negocio que en uso real (numeracion, coste medio, reservas, vencimientos, eventos):
el seed solo llama a los endpoints con un operador temporal (`seed@vivero.invalid`, Admin de la empresa demo) y un
reloj simulado POR CONTEXTO (`clock.use_clock`), de modo que los documentos quedan fechados en el pasado en orden
cronologico y las peticiones reales del proceso no ven el reloj falso.

- **Atomico e idempotente**: todo ocurre en UNA transaccion sobre una conexion; o se crea la empresa completa o nada.
  Si la empresa demo ya existe no hace nada (solo resincroniza los permisos del rol demo).
- **Un solo sembrador**: `pg_try_advisory_xact_lock` al principio de la transaccion (dos procesos no siembran a la vez).
- **Separacion**: el unico miembro de la empresa demo (ademas de los vendedores ficticios, sin contrasena) es el
  usuario demo `demo@vivero.invalid`; ningun usuario real es miembro de ella ni el demo de otras empresas.
- **Sin DDL**: solo DML (funciona con el rol `erp_app`).

Limitaciones documentadas: las marcas de tiempo de BD (`created_at`, auditoria) son las reales del momento de la
carga; las fechas de negocio (documento, vencimiento, pago) y `confirmed_at/validated_at` siguen el reloj simulado.
"""

import functools
import heapq
import logging
import random
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import select, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from erp.config import get_settings
from erp.modules.core import auth_service
from erp.modules.core.company_service import create_company
from erp.modules.core.demo import (
    DEMO_COMPANY_NAME,
    DEMO_COMPANY_TAX_ID,
    DEMO_EMAIL,
    DEMO_NAME,
    DEMO_PASSWORD_HASH,
    DEMO_ROLE_DESCRIPTION,
    DEMO_ROLE_NAME,
    DEMO_SEED_EMAIL,
    demo_permission_codes,
)
from erp.modules.core.models import Company, Membership, MembershipRole, Role, RolePermission, User
from erp.modules.core.schemas import CompanyCreate
from erp.seeds import demo_data as dd
from erp.seeds.reference import sync_reference_data
from erp.shared.clock import use_clock, utcnow
from erp.shared.context import RequestContext, set_ctx
from erp.shared.middleware import quiet_requests
from erp.shared.passwords import hash_password
from erp.shared.schemas import AddressIn

log = structlog.get_logger()
API = "/api/v1"
TZ = ZoneInfo("America/Bogota")
LOCK_KEY = 0x4552_5044_454D_4F31  # "ERPDEMO1": clave del advisory lock del seed
HISTORY_DAYS = 178
Json = dict[str, Any]


class SeedError(RuntimeError):
    pass


def _d2(x: Decimal | float | str) -> str:
    return str(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


# ====================================================================== escenario
@dataclass
class Sale:
    day: int  # hace cuantos dias se crea (presupuesto o pedido)
    cust: str
    wh: str
    lines: list[tuple[str, int, int]]  # (sku, cantidad, descuento %)
    quote: bool = False  # nace como presupuesto aceptado -> pedido
    confirm: bool = True
    deliver_after: int | None = 1  # None = no se entrega (reservas vivas)
    deliver_only: dict[str, float] | None = None  # entrega parcial {sku: fraccion de lo reservado}; el resto, nada
    cap: float = 0.5  # fraccion maxima del stock disponible que puede consumir (1.0 = sin limite)
    invoice_after: int = 0  # dias tras la entrega
    pay: str = "auto"  # auto | none
    credit: tuple[int, dict[str, int]] | None = None  # (dias tras facturar, {sku: cantidad})
    cancel_after: int | None = None
    direct: bool = False  # factura directa de servicios (sin pedido)
    allow_short: bool = False  # se crea aunque falte stock (sin reserva total)


@dataclass
class _Ctx:
    """Estado mutable del seed: cliente HTTP, maestros, modelo de stock y cola cronologica de eventos."""

    c: Any
    today: date
    email: str
    password: str
    db: Session
    company_id: Any
    rng: random.Random = field(default_factory=lambda: random.Random(20260101))  # noqa: S311 - datos de demostracion deterministas
    prod: dict[str, Json] = field(default_factory=dict)
    wh: dict[str, str] = field(default_factory=dict)
    part: dict[str, Json] = field(default_factory=dict)
    tax: dict[str, dict[str, str]] = field(default_factory=dict)
    method: dict[str, str] = field(default_factory=dict)
    stock: dict[tuple[str, str], int] = field(default_factory=dict)
    resv: dict[tuple[str, str], int] = field(default_factory=dict)
    heap: list[tuple[int, int, Callable[[], None]]] = field(default_factory=list)
    seq: int = 0
    cur: date | None = None
    inv_no: dict[str, int] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)

    # ------------------------------------------------------------------ infraestructura
    def clock(self) -> datetime:
        if self.cur is None or self.cur >= self.today:
            return datetime.now(UTC)
        return datetime(self.cur.year, self.cur.month, self.cur.day, 15, 0, tzinfo=UTC)  # 10:00 en Bogota

    def count(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n

    def login(self) -> None:
        self.c.cookies.clear()
        self.c.headers.pop("X-CSRF-Token", None)
        r = self.c.post(f"{API}/auth/login", json={"email": self.email, "password": self.password})
        if r.status_code != 200:
            raise SeedError(f"login del operador del seed: {r.status_code}")
        self.c.headers["X-CSRF-Token"] = self.c.cookies.get("erp_csrf") or ""

    def api(self, method: str, path: str, body: Json | None = None, ok: int = 200) -> Any:
        for attempt in (1, 2):
            r = self.c.request(method, f"{API}{path}", json=body)
            if r.status_code == 401 and attempt == 1:  # sesion caducada por inactividad: se renueva una vez
                self.login()
                continue
            if r.status_code != ok:
                raise SeedError(f"seed-demo {method} {path}: {r.status_code} {r.text[:400]}")
            return r.json() if r.content else None

    def d(self, days_ago: int) -> date:
        return self.today - timedelta(days=days_ago)

    def at(self, when: date, fn: Callable[[], None]) -> None:
        """Programa `fn` para la fecha `when` (si es futura, se ignora). Orden estable dentro del mismo dia."""
        if when > self.today:
            return
        if self.cur is not None and when < self.cur:
            when = self.cur
        self.seq += 1
        heapq.heappush(self.heap, (when.toordinal(), self.seq, fn))

    def run(self) -> None:
        while self.heap:
            ordinal, _, fn = heapq.heappop(self.heap)
            self.cur = date.fromordinal(ordinal)
            fn()
        self.cur = self.today

    # ------------------------------------------------------------------ stock (modelo para dimensionar ventas)
    def avail(self, sku: str, wh: str) -> int:
        return self.stock.get((sku, wh), 0) - self.resv.get((sku, wh), 0)

    def add_stock(self, sku: str, wh: str, qty: int) -> None:
        self.stock[(sku, wh)] = self.stock.get((sku, wh), 0) + qty

    def is_storable(self, sku: str) -> bool:
        return bool(self.prod[sku]["type"] == "storable")

    # ------------------------------------------------------------------ maestros
    def masters(self) -> None:
        a = self.api
        for name in dd.CATEGORIES:
            cat = a("POST", "/product-categories", {"name": name}, 201)
            self.tax.setdefault("cat", {})[name] = cat["id"]
        uc = a(
            "POST",
            "/uom-categories",
            {"name": "Unidad", "reference_uom": {"code": "UD", "name": "Unidad", "rounding": "1"}},
            201,
        )
        uoms = {"UD": uc["uoms"][0]["id"]}
        uoms["BOLSA"] = a(
            "POST",
            "/uoms",
            {"category_id": uc["id"], "code": "BOLSA", "name": "Bolsa", "ratio": "1", "rounding": "1"},
            201,
        )["id"]
        kg = a(
            "POST",
            "/uom-categories",
            {"name": "Peso", "reference_uom": {"code": "KG", "name": "Kilogramo", "rounding": "0.01"}},
            201,
        )
        uoms["KG"] = kg["uoms"][0]["id"]
        hr = a(
            "POST",
            "/uom-categories",
            {"name": "Tiempo", "reference_uom": {"code": "H", "name": "Hora", "rounding": "0.5"}},
            201,
        )
        uoms["H"] = hr["uoms"][0]["id"]
        for key, (sale_name, buy_name, rate) in dd.TAXES.items():
            self.tax.setdefault("sale", {})[key] = a(
                "POST", "/taxes", {"name": sale_name, "rate": rate, "scope": "sale"}, 201
            )["id"]
            self.tax.setdefault("purchase", {})[key] = a(
                "POST", "/taxes", {"name": buy_name, "rate": rate, "scope": "purchase"}, 201
            )["id"]
        terms: dict[str, str] = {}
        for name, days in dd.PAYMENT_TERMS:
            terms[name] = a("POST", "/payment-terms", {"name": name, "lines": [{"percent": "100", "days": days}]}, 201)[
                "id"
            ]
        for code, name, kind in dd.PAYMENT_METHODS:
            self.method[code] = a("POST", "/payment-methods", {"code": code, "name": name, "kind": kind}, 201)["id"]
        for code, name, street, zip_ in dd.WAREHOUSES:
            w = a("POST", "/inventory/warehouses", {
                "code": code, "name": name,
                "address": {"street": street, "city": "Bogotá", "postal_code": zip_, "province": "Bogotá D.C.", "country_code": "CO"},
            }, 201)  # fmt: skip
            self.wh[code] = w["id"]
        for p in dd.PRODUCTS:
            body: Json = {
                "sku": p.sku, "name": p.name, "description": p.desc or None, "type": p.type,
                "category_id": self.tax["cat"][p.cat], "uom_id": uoms[p.uom],
                "sale_price": str(p.price), "standard_cost": str(p.cost),
                "sale_tax_ids": [self.tax["sale"][p.tax]], "purchase_tax_ids": [self.tax["purchase"][p.tax]] if p.type != "service" else [],
            }  # fmt: skip
            self.prod[p.sku] = a("POST", "/products", body, 201)
        crew = self._salespeople_ids()
        for kind, plist, path in (("customer", dd.CUSTOMERS, "/customers"), ("supplier", dd.SUPPLIERS, "/suppliers")):
            for q in plist:
                pb: Json = {
                    "code": q.code, "name": q.name, "tax_id": q.tax_id, "email": q.email, "phone": q.phone,
                    "addresses": [{"type": "billing", "label": "Fiscal", "is_default": True, "street": q.street, "city": q.city,
                                   "postal_code": q.zip_, "province": q.province, "country_code": "CO"}],
                    "contacts": [{"name": q.contact, "role": "Compras" if kind == "customer" else "Comercial",
                                  "email": q.email, "phone": q.phone, "is_primary": True}] if q.contact else [],
                }  # fmt: skip
                if kind == "customer":
                    pb |= {"customer_payment_term_id": terms[q.term], "customer_payment_method_id": self.method[q.method],
                           "credit_limit": str(q.credit), "salesperson_id": crew[q.salesperson]}  # fmt: skip
                else:
                    pb |= {
                        "supplier_payment_term_id": terms[q.term],
                        "supplier_payment_method_id": self.method[q.method],
                    }
                self.part[q.code] = a("POST", path, pb, 201)
        s = a("GET", "/companies/current/settings")
        a("PATCH", "/companies/current/settings", {
            "version": s["version"], "default_warehouse_id": self.wh["INV"], "default_payment_term_id": terms["30 días"],
            "tax_id_uniqueness": "warn",
        })  # fmt: skip
        self.count("categorias", len(dd.CATEGORIES))
        self.count("productos", len(dd.PRODUCTS))
        self.count("clientes", len(dd.CUSTOMERS))
        self.count("proveedores", len(dd.SUPPLIERS))
        self.count("almacenes", len(dd.WAREHOUSES))
        # El ejercicio del anio actual lo crea la empresa; si el historial cruza de anio hace falta el anterior.
        first = self.d(HISTORY_DAYS).year
        for year in range(first, self.today.year):
            a(
                "POST",
                "/fiscal-years",
                {"code": str(year), "start_date": f"{year}-01-01", "end_date": f"{year}-12-31"},
                201,
            )

    def _salespeople_ids(self) -> list[str]:
        """Vendedores ficticios (sin contrasena utilizable) con rol Ventas: aparecen como vendedor en los documentos."""
        db, cid = self.db, self.company_id
        roles = {r["name"]: r["id"] for r in self.api("GET", "/roles")}
        out: list[str] = []
        set_ctx(db, RequestContext(user_id=None, company_id=cid, system=True, request_id="seed-demo"))
        for name, email in dd.SALESPEOPLE:
            u = User(email=email, name=name, password_hash=DEMO_PASSWORD_HASH, is_active=True)
            db.add(u)
            db.flush()
            m = Membership(company_id=cid, user_id=u.id, is_default=True, is_active=True)
            db.add(m)
            db.flush()
            db.add(MembershipRole(company_id=cid, membership_id=m.id, role_id=roles["Ventas"]))
            db.flush()
            out.append(str(u.id))
        db.commit()
        return out

    # ------------------------------------------------------------------ compras
    def purchase(
        self, day: int, supplier: str, wh: str, items: list[tuple[str, int]], *, receive: float | None = 1.0,
        recv_after: int = 2, inv_after: int = 1, pay: tuple[str, float, int] | None = ("full", 1.0, 0), confirm: bool = True,
    ) -> None:  # fmt: skip
        """Orden de compra -> (recepcion total/parcial) -> factura de proveedor -> pago. `pay=(modo, fraccion, dias extra)`."""
        when = self.d(day)

        def start() -> None:
            lines = []
            for sku, qty in items:
                cost = self.rng.uniform(0.94, 1.06) * float(self.prod[sku]["standard_cost"])
                lines.append(
                    {
                        "product_id": self.prod[sku]["id"],
                        "quantity": str(qty),
                        "unit_price": str(int(round(cost / 50) * 50)),
                    }
                )
            o = self.api("POST", "/purchases/orders", {
                "partner_id": self.part[supplier]["id"], "warehouse_id": self.wh[wh], "date": self.cur.isoformat() if self.cur else None,
                "expected_date": (when + timedelta(days=recv_after)).isoformat(), "lines": lines,
            }, 201)  # fmt: skip
            self.count("ordenes_compra")
            if not confirm:
                return
            o = self.api("POST", f"/purchases/orders/{o['id']}/confirm", {"version": o["version"]})
            if receive is not None:
                self.at(when + timedelta(days=recv_after), lambda: do_receive(o))

        def do_receive(o: Json) -> None:
            assert receive is not None
            body: Json = {"order_id": o["id"], "date": self.cur.isoformat() if self.cur else None}
            if receive < 1:
                body["lines"] = [
                    {"order_line_id": ln["id"], "quantity": str(max(1, int(float(ln["quantity"]) * receive)))}
                    for ln in o["lines"]
                ]
            r = self.api("POST", "/purchases/receipts", body, 201)
            r = self.api("POST", f"/purchases/receipts/{r['id']}/validate", {"version": r["version"]})
            for ln in r["lines"]:
                ol = next(x for x in o["lines"] if x["id"] == ln["order_line_id"])
                self.add_stock(self._sku(ol), wh, int(float(ln["quantity"])))
            self.count("recepciones")
            self.at(self.cur + timedelta(days=inv_after) if self.cur else when, lambda: do_invoice(o, r))

        def do_invoice(o: Json, r: Json) -> None:
            n = self.inv_no[supplier] = self.inv_no.get(supplier, 0) + 1
            number = f"{supplier[-3:]}-{self.cur.year if self.cur else 0}-{n:04d}"
            body: Json = {"supplier_invoice_number": number, "date": self.cur.isoformat() if self.cur else None}
            if receive is not None and receive < 1:
                body |= {"source_type": "receipt", "source_ids": [r["id"]]}
            else:
                body |= {"source_type": "order", "source_ids": [o["id"]]}
            inv = self.api("POST", "/purchases/invoices/generate", body, 201)
            inv = self.api("POST", f"/purchases/invoices/{inv['id']}/confirm", {"version": inv["version"]})
            self.count("facturas_proveedor")
            if pay is None:
                return
            due = date.fromisoformat(inv["installments"][-1]["due_date"]) if inv["installments"] else self.cur
            assert due is not None
            self.at(due + timedelta(days=pay[2] + self.rng.randint(-3, 6)), lambda: do_pay(inv))

        def do_pay(inv: Json) -> None:
            assert pay is not None
            cur = self.api("GET", f"/purchases/invoices/{inv['id']}")
            amount = Decimal(cur["amount_residual"])
            if amount <= 0:
                return
            if pay[1] < 1:
                amount = (amount * Decimal(str(pay[1]))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            self.api("POST", "/treasury/payments", {
                "direction": "outbound", "partner_id": inv["partner"]["partner_id"], "date": self.cur.isoformat() if self.cur else None,
                "amount": str(amount), "payment_method_id": self.method["TRF"], "reference": f"TRF pago {cur['internal_number']}",
                "allocations": [{"document_type": "supplier_invoice", "document_id": inv["id"], "amount": str(amount)}],
            }, 201)  # fmt: skip
            self.count("pagos")

        self.at(when, start)

    def plan_purchases(self) -> None:
        by_sup: dict[str, list[dd.Product]] = {}
        for p in dd.PRODUCTS:
            if p.supplier:
                by_sup.setdefault(p.supplier, []).append(p)
        retail = {"INT-003", "INT-004", "INT-006", "INT-008", "SUC-001", "SUC-002", "SUC-003", "SUC-004", "SUC-005", "EXT-001", "EXT-006",
                  "MAC-001", "MAC-002", "MAC-003", "MAC-005", "SUS-001", "SUS-002", "SUS-004", "SUS-005", "HER-002", "HER-003", "HER-004", "ORQ-001"}  # fmt: skip
        first_day = {"P-00001": 176, "P-00002": 174, "P-00004": 170, "P-00005": 168, "P-00003": 160, "P-00006": 158}
        for sup, products in by_sup.items():
            items = [(p.sku, p.init_qty) for p in products if p.init_qty > 0]
            self.purchase(first_day[sup], sup, "INV", items, recv_after=3, pay=("full", 1.0, 0))
            small = [(sku, max(3, int(q * 0.3))) for sku, q in items if sku in retail]
            if small:
                self.purchase(first_day[sup] - 4, sup, "PDV", small, recv_after=2, pay=("full", 1.0, 2))
        # reposiciones periodicas (no todas las referencias ni todos los proveedores cada vez)
        no_restock = {"FRU-003", "ORQ-003"}
        for day in (122, 84, 50, 18):
            for sup, products in by_sup.items():
                if self.rng.random() < 0.25:
                    continue
                pick = [p for p in products if p.sku not in no_restock and p.init_qty > 0 and self.rng.random() < 0.6]
                if not pick:
                    continue
                wh = "PDV" if self.rng.random() < 0.3 else "INV"
                if wh == "PDV":
                    pick = [p for p in pick if p.sku in retail]
                if not pick:
                    continue
                items = [(p.sku, max(4, int(p.init_qty * self.rng.uniform(0.35, 0.7)))) for p in pick]
                mode = self.rng.random()
                pay = ("full", 1.0, 0) if mode < 0.7 else (("part", 0.5, 4) if mode < 0.85 else None)
                self.purchase(day + self.rng.randint(-5, 5), sup, wh, items, pay=pay)
        # casos especiales: recepcion parcial, orden pendiente de recibir y borrador
        self.purchase(
            40,
            "P-00001",
            "INV",
            [("INT-001", 20), ("INT-002", 10), ("EXT-004", 12)],
            receive=0.6,
            recv_after=4,
            pay=("part", 0.5, 3),
        )
        self.purchase(8, "P-00005", "INV", [("SUS-001", 100), ("SUS-003", 300), ("SUS-004", 60)], receive=None)
        self.purchase(3, "P-00002", "INV", [("ORQ-003", 20), ("ORQ-001", 12)], confirm=False, receive=None)

    # ------------------------------------------------------------------ ajustes de stock
    def adjustment(self, day: int, wh: str, reason: str, picks: int, sign: int, confirm: bool = True) -> None:
        def run() -> None:
            lines = []
            cands = [s for (s, w), q in sorted(self.stock.items()) if w == wh and self.avail(s, w) >= 12]
            for sku in self.rng.sample(cands, min(picks, len(cands))):
                qty = self.rng.randint(2, 6)
                lines.append(
                    {
                        "product_id": self.prod[sku]["id"],
                        "quantity_delta": str(sign * qty),
                        "_sku": sku,
                        "_q": sign * qty,
                    }
                )
            if not lines:
                return
            body = {"warehouse_id": self.wh[wh], "reason": reason, "date": self.cur.isoformat() if self.cur else None,
                    "lines": [{k: v for k, v in ln.items() if not k.startswith("_")} for ln in lines]}  # fmt: skip
            adj = self.api("POST", "/inventory/adjustments", body, 201)
            self.count("ajustes")
            if confirm:
                self.api("POST", f"/inventory/adjustments/{adj['id']}/confirm", {"version": adj["version"]})
                for ln in lines:
                    self.add_stock(str(ln["_sku"]), wh, int(ln["_q"]))

        self.at(self.d(day), run)

    # ------------------------------------------------------------------ ventas
    def sale(self, s: Sale) -> None:
        self.at(self.d(s.day), lambda: self._sale_start(s))

    def _line(self, sku: str, qty: int, disc: int) -> Json:
        ln: Json = {
            "product_id": self.prod[sku]["id"],
            "quantity": str(qty),
            "unit_price": str(self.prod[sku]["sale_price"].split(".")[0]),
        }
        if disc:
            ln["discount_percent"] = str(disc)
        return ln

    def _sale_start(self, s: Sale) -> None:
        assert self.cur is not None
        cust = self.part[s.cust]
        if s.direct:
            inv = self.api("POST", "/sales/invoices", {"partner_id": cust["id"], "date": self.cur.isoformat(), "lines": [self._line(k, q, dsc) for k, q, dsc in s.lines]}, 201)  # fmt: skip
            inv = self.api("POST", f"/sales/invoices/{inv['id']}/confirm", {"version": inv["version"]})
            self.count("facturas_venta")
            self._plan_payment(s, inv)
            return
        fitted: list[tuple[str, int, int]] = []
        for sku, qty, disc in s.lines:
            q = (
                qty
                if not self.is_storable(sku)
                else (qty if s.allow_short else min(qty, int(self.avail(sku, s.wh) * s.cap)))
            )
            if q > 0:
                fitted.append((sku, q, disc))
        if not fitted or (
            not s.allow_short
            and not any(self.is_storable(k) for k, _, _ in fitted)
            and any(self.is_storable(k) for k, _, _ in s.lines)
        ):
            return  # sin stock para este pedido: no se crea
        body: Json = {"partner_id": cust["id"], "warehouse_id": self.wh[s.wh], "date": self.cur.isoformat(), "lines": [self._line(k, q, dsc) for k, q, dsc in fitted]}  # fmt: skip
        if s.quote:
            body.pop("warehouse_id")
            body["valid_until"] = (self.cur + timedelta(days=15)).isoformat()
            q = self.api("POST", "/sales/quotes", body, 201)
            q = self.api("POST", f"/sales/quotes/{q['id']}/send", {"version": q["version"]})
            self.count("presupuestos")
            self.at(self.cur + timedelta(days=self.rng.randint(1, 4)), lambda: self._accept(s, q, fitted))
            return
        o = self.api("POST", "/sales/orders", body, 201)
        self.count("pedidos")
        self._confirmed(s, o, fitted)

    def _accept(self, s: Sale, q: Json, fitted: list[tuple[str, int, int]]) -> None:
        q = self.api("POST", f"/sales/quotes/{q['id']}/accept", {"version": q["version"]})
        o = self.api(
            "POST",
            f"/sales/quotes/{q['id']}/convert-to-order",
            {"version": q["version"], "warehouse_id": self.wh[s.wh]},
            201,
        )
        self.count("pedidos")
        # el stock pudo moverse entre el presupuesto y la aceptacion: se recorta lo que ya no hay
        self._confirmed(s, o, fitted)

    def _confirmed(self, s: Sale, o: Json, fitted: list[tuple[str, int, int]]) -> None:
        assert self.cur is not None
        if not s.confirm:
            return
        o = self.api("POST", f"/sales/orders/{o['id']}/confirm", {"version": o["version"]})
        for ln in o["lines"]:
            sku = next(k for k, v in self.prod.items() if v["id"] == ln["product_id"])
            if self.is_storable(sku):
                self.resv[(sku, s.wh)] = self.resv.get((sku, s.wh), 0) + int(float(ln["qty_reserved"]))
        if s.cancel_after is not None:
            self.at(self.cur + timedelta(days=s.cancel_after), lambda: self._cancel(s, o))
            return
        if s.deliver_after is not None:
            self.at(self.cur + timedelta(days=s.deliver_after), lambda: self._deliver(s, o))

    def _cancel(self, s: Sale, o: Json) -> None:
        cur = self.api("GET", f"/sales/orders/{o['id']}")
        self.api(
            "POST",
            f"/sales/orders/{o['id']}/cancel",
            {"version": cur["version"], "reason": "El cliente pospuso la obra"},
        )
        for ln in cur["lines"]:
            sku = next(k for k, v in self.prod.items() if v["id"] == ln["product_id"])
            if self.is_storable(sku):
                self.resv[(sku, s.wh)] = self.resv.get((sku, s.wh), 0) - int(float(ln["qty_reserved"]))
        self.count("pedidos_cancelados")

    def _deliver(self, s: Sale, o: Json) -> None:
        assert self.cur is not None
        cur = self.api("GET", f"/sales/orders/{o['id']}")
        lines: list[Json] = []
        for ln in cur["lines"]:
            sku = self._sku(ln)
            if not self.is_storable(sku):
                continue
            q = min(int(float(ln["quantity"])) - int(float(ln["qty_delivered"])), int(float(ln["qty_reserved"])))
            if s.deliver_only is not None:
                q = int(q * s.deliver_only.get(sku, 0))
            q = min(q, self.stock.get((sku, s.wh), 0))
            if q > 0:
                lines.append({"order_line_id": ln["id"], "quantity": str(q)})
        if lines:
            d = self.api(
                "POST", "/sales/deliveries", {"order_id": o["id"], "date": self.cur.isoformat(), "lines": lines}, 201
            )
            d = self.api("POST", f"/sales/deliveries/{d['id']}/validate", {"version": d["version"]})
            for dl in d["lines"]:
                ol = next(x for x in cur["lines"] if x["id"] == dl["order_line_id"])
                sku = self._sku(ol)
                q = int(float(dl["quantity"]))
                self.stock[(sku, s.wh)] = self.stock.get((sku, s.wh), 0) - q
                self.resv[(sku, s.wh)] = self.resv.get((sku, s.wh), 0) - q
            self.count("albaranes")
        elif any(self.is_storable(self._sku(ln)) for ln in cur["lines"]):
            return  # nada que entregar (sin stock): el pedido queda abierto y no se factura
        self.at(self.cur + timedelta(days=s.invoice_after), functools.partial(self._invoice, s, o))

    def _sku(self, line: Json) -> str:
        return next(k for k, v in self.prod.items() if v["id"] == line["product_id"])

    def _invoice(self, s: Sale, o: Json) -> None:
        assert self.cur is not None
        invs = self.api("POST", "/sales/invoices/generate", {"source_type": "order", "source_ids": [o["id"]], "date": self.cur.isoformat(), "invoice_policy": "delivered"}, 201)  # fmt: skip
        for inv in invs:
            inv = self.api("POST", f"/sales/invoices/{inv['id']}/confirm", {"version": inv["version"]})
            self.count("facturas_venta")
            if s.credit is not None:
                self.at(self.cur + timedelta(days=s.credit[0]), functools.partial(self._credit, s, inv))
            self._plan_payment(s, inv)

    def _credit(self, s: Sale, inv: Json) -> None:
        assert s.credit is not None
        cur = self.api("GET", f"/sales/invoices/{inv['id']}")
        lines = [
            {"invoice_line_id": ln["id"], "quantity": str(s.credit[1][self._sku(ln)])}
            for ln in cur["lines"]
            if ln["product_id"] and self._sku(ln) in s.credit[1]
        ]
        cn = self.api("POST", f"/sales/invoices/{inv['id']}/credit-note", {"reason": "Devolución de plantas en mal estado de recepción", "mode": "partial", "lines": lines}, 201)  # fmt: skip
        self.api("POST", f"/sales/invoices/{cn['id']}/confirm", {"version": cn["version"]})
        self.count("rectificativas")

    def _plan_payment(self, s: Sale, inv: Json) -> None:
        if s.pay == "none":
            return
        cust = next(p for p in dd.CUSTOMERS if p.code == s.cust)
        inv_date = date.fromisoformat(inv["date"])
        due = date.fromisoformat(inv["installments"][-1]["due_date"]) if inv["installments"] else inv_date
        r = self.rng.random()
        if s.pay == "partial":
            mode, frac, when = "part", 0.5, inv_date + timedelta(days=3)
        elif cust.term == "Contado":
            mode, frac, when = "full", 1.0, inv_date
        elif s.cust == "C-00006":  # mal pagador: abona poco y tarde
            mode, frac, when = ("part", 0.3, due + timedelta(days=12)) if r < 0.5 else ("none", 0.0, due)
        elif r < 0.70:
            mode, frac, when = "full", 1.0, due + timedelta(days=self.rng.randint(-6, 9))
        elif r < 0.82:
            mode, frac, when = "part", self.rng.choice([0.4, 0.5, 0.6]), due + timedelta(days=self.rng.randint(-3, 10))
        else:
            return  # sin cobrar: queda pendiente o vencida
        if mode == "none":
            return
        when = max(when, inv_date)
        self.at(when, lambda: self._collect(inv, cust.method, frac))

    def _collect(self, inv: Json, method: str, frac: float) -> None:
        cur = self.api("GET", f"/sales/invoices/{inv['id']}")
        amount = Decimal(cur["amount_residual"])
        if amount <= 0:
            return
        if frac < 1:
            amount = (amount * Decimal(str(frac))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        self.api("POST", "/treasury/payments", {
            "direction": "inbound", "partner_id": inv["partner"]["partner_id"], "date": self.cur.isoformat() if self.cur else None,
            "amount": str(amount), "payment_method_id": self.method[method], "reference": f"Cobro {cur['number']}",
            "allocations": [{"document_type": "sales_invoice", "document_id": inv["id"], "amount": str(amount)}],
        }, 201)  # fmt: skip
        self.count("cobros")

    # ------------------------------------------------------------------ guion de ventas
    def plan_sales(self) -> None:
        rng = self.rng
        persons = ["C-00009", "C-00010", "C-00011"]
        biz = ["C-00003", "C-00004", "C-00007", "C-00008", "C-00012"]
        big = ["C-00001", "C-00002", "C-00005", "C-00006"]
        retail_pool = ["INT-001", "INT-003", "INT-004", "INT-006", "INT-008", "SUC-001", "SUC-002", "SUC-003", "SUC-004", "SUC-005", "MAC-001",
                       "MAC-002", "MAC-003", "MAC-005", "SUS-001", "SUS-002", "SUS-004", "SUS-005", "ORQ-001", "HER-002", "HER-003", "HER-004", "EXT-006", "EXT-001"]  # fmt: skip
        biz_pool = ["INT-003", "INT-004", "INT-005", "INT-006", "INT-007", "INT-008", "EXT-001", "EXT-003", "EXT-006", "ORQ-001", "ORQ-002", "MAC-002", "MAC-003", "MAC-004", "SUS-001"]  # fmt: skip
        big_pool = [
            "EXT-002",
            "EXT-003",
            "EXT-004",
            "EXT-005",
            "EXT-007",
            "FRU-001",
            "FRU-002",
            "FRU-004",
            "MAC-004",
            "SUS-001",
            "SUS-004",
            "INT-007",
        ]
        buckets = [(177, 150, 4), (149, 120, 6), (119, 90, 7), (89, 60, 8), (59, 30, 10), (29, 1, 11)]
        for hi, lo, n in buckets:
            for _ in range(n):
                day = rng.randint(lo, hi)
                r = rng.random()
                if r < 0.42:
                    cust, wh = rng.choice(persons), ("PDV" if rng.random() < 0.85 else "INV")
                    skus = rng.sample(retail_pool, rng.randint(1, 3))
                    lines = [(k, rng.randint(1, 3), 0) for k in skus]
                elif r < 0.72:
                    cust, wh = rng.choice(biz), "INV"
                    lines = [(k, rng.randint(4, 14), 0) for k in rng.sample(biz_pool, rng.randint(2, 4))]
                    if rng.random() < 0.3:
                        lines.append(("SRV-002", rng.randint(4, 12), 0))
                else:
                    cust, wh = rng.choice(big), "INV"
                    disc = rng.choice([0, 5, 8])
                    lines = [(k, rng.randint(12, 45), disc) for k in rng.sample(big_pool, rng.randint(2, 4))]
                    lines = [(k, (rng.randint(30, 120) if k == "SUS-003" else q), d) for k, q, d in lines]
                    if rng.random() < 0.5:
                        lines.append(
                            rng.choice([("SRV-001", 1, 0), ("SRV-003", 1, 0), ("SRV-004", rng.randint(6, 16), 0)])
                        )
                self.sale(
                    Sale(
                        day,
                        cust,
                        wh,
                        lines,
                        quote=cust in big and rng.random() < 0.4,
                        deliver_after=rng.randint(0, 3),
                        invoice_after=rng.randint(0, 2),
                        pay="partial" if (lo < 30 and cust in big and rng.random() < 0.5) else "auto",
                    )
                )
        # mantenimiento periodico facturado directamente (curva estable mes a mes)
        for cust, hours in (("C-00007", 10), ("C-00001", 16), ("C-00002", 20)):
            for day in (150, 120, 90, 60, 30, 2):
                self.sale(Sale(day + rng.randint(-2, 2), cust, "INV", [("SRV-002", hours, 0)], direct=True))
        # --- casos que conviene ver en pantalla
        self.sale(Sale(150, "C-00005", "INV", [("EXT-004", 20, 5), ("EXT-003", 30, 5), ("FRU-002", 15, 5), ("SRV-001", 1, 0)], quote=True, deliver_after=3, invoice_after=1, credit=(12, {"EXT-003": 4}), cap=1.0))  # fmt: skip
        self.sale(
            Sale(60, "C-00003", "INV", [("INT-005", 6, 0), ("MAC-002", 6, 0)], cancel_after=2, pay="none", cap=1.0)
        )  # pedido cancelado
        self.sale(Sale(22, "C-00006", "INV", [("EXT-005", 40, 5), ("EXT-002", 30, 5), ("FRU-001", 25, 5)], deliver_after=2, deliver_only={"EXT-005": 1.0, "EXT-002": 0.4}, cap=1.0, invoice_after=0))  # fmt: skip  # entrega parcial
        self.sale(
            Sale(7, "C-00005", "INV", [("FRU-003", 4, 0), ("EXT-004", 6, 0)], deliver_after=2, cap=1.0)
        )  # deja FRU-003 casi agotado
        self.sale(
            Sale(9, "C-00004", "INV", [("ORQ-003", 6, 0), ("INT-005", 4, 0)], deliver_after=None, allow_short=True)
        )  # sin stock: no reserva
        self.sale(
            Sale(4, "C-00007", "INV", [("INT-002", 4, 0), ("MAC-002", 6, 0)], deliver_after=None, cap=1.0)
        )  # confirmado con reservas
        self.sale(Sale(2, "C-00003", "INV", [("INT-007", 3, 0), ("INT-001", 2, 0)], confirm=False))  # borrador
        # --- presupuestos
        self.quote_only(110, "C-00007", [("INT-002", 6, 0), ("MAC-002", 10, 0)], "expired")
        self.quote_only(95, "C-00008", [("INT-003", 12, 0), ("SUS-001", 10, 0)], "expired")
        self.quote_only(80, "C-00002", [("SRV-001", 1, 0), ("SRV-003", 1, 0)], "rejected")
        self.quote_only(6, "C-00006", [("SRV-003", 1, 0), ("EXT-003", 20, 5)], "sent")
        self.quote_only(2, "C-00001", [("EXT-004", 8, 0), ("FRU-001", 10, 0)], "draft")

    def quote_only(self, day: int, cust: str, lines: list[tuple[str, int, int]], outcome: str) -> None:
        def run() -> None:
            assert self.cur is not None
            valid = self.cur + timedelta(days=15 if outcome != "sent" else 24)
            q = self.api("POST", "/sales/quotes", {"partner_id": self.part[cust]["id"], "date": self.cur.isoformat(), "valid_until": valid.isoformat(), "lines": [self._line(k, n, d) for k, n, d in lines]}, 201)  # fmt: skip
            self.count("presupuestos")
            if outcome == "draft":
                return
            q = self.api("POST", f"/sales/quotes/{q['id']}/send", {"version": q["version"]})
            if outcome == "rejected":
                self.at(self.cur + timedelta(days=3), lambda: self.api("POST", f"/sales/quotes/{q['id']}/reject", {"version": q["version"], "reason": "Presupuesto superior al aprobado por la asamblea"}))  # fmt: skip

        self.at(self.d(day), run)

    # ------------------------------------------------------------------ ajustes de stock y verificacion
    def plan_adjustments(self) -> None:
        self.adjustment(130, "INV", "Merma por plaga de cochinilla en invernadero", 3, -1)
        self.adjustment(90, "PDV", "Conteo físico: diferencias de inventario", 3, +1)
        self.adjustment(30, "INV", "Plantas afectadas por exceso de riego", 2, -1)
        self.adjustment(4, "PDV", "Rotura de macetas en exhibición (pendiente de aprobar)", 2, -1, confirm=False)

    def verify(self, db: Session) -> None:
        chk = self.api("GET", "/inventory/integrity-check")
        if not chk["ok"]:
            raise SeedError(f"integrity-check no ok tras el seed: {chk['mismatches'][:3]}")
        for view in ("v_stock_integrity", "v_cost_integrity", "v_reservation_integrity"):
            n = db.execute(text(f"select count(*) from {view}")).scalar_one()  # noqa: S608 - nombres fijos
            if n:
                raise SeedError(f"{view} tiene {n} filas tras el seed")


# ====================================================================== rol y usuario demo
def sync_demo_role(db: Session, company_id: Any) -> bool:
    """Deja el rol demo con EXACTAMENTE los permisos de solo lectura actuales. Devuelve True si cambio algo."""
    set_ctx(db, RequestContext(system=True, company_id=company_id, request_id="seed-demo"))
    role = db.execute(
        select(Role)
        .where(Role.company_id == company_id, Role.name == DEMO_ROLE_NAME)
        .execution_options(skip_tenant=True)
    ).scalar_one_or_none()
    if role is None:
        return False
    wanted = set(demo_permission_codes())
    rows = (
        db.execute(select(RolePermission).where(RolePermission.role_id == role.id).execution_options(skip_tenant=True))
        .scalars()
        .all()
    )
    have = {r.permission_code for r in rows}
    changed = False
    for r in rows:
        if r.permission_code not in wanted:
            db.delete(r)
            changed = True
    for code in sorted(wanted - have):
        db.add(RolePermission(company_id=company_id, role_id=role.id, permission_code=code))
        changed = True
    if changed:
        db.flush()
    return changed


# ====================================================================== punto de entrada
def demo_company_id(db: Session) -> Any:
    return db.execute(
        select(Company.id).where(Company.tax_id == DEMO_COMPANY_TAX_ID).execution_options(skip_tenant=True)
    ).scalar_one_or_none()


def seed_demo(conn: Connection) -> dict[str, int] | None:
    """Siembra la empresa demo sobre `conn` (el llamador abre y confirma la transaccion). None = ya existia u ocupado."""
    from fastapi.testclient import TestClient

    from erp.main import create_app
    from erp.shared.db import get_db

    got = conn.execute(text("select pg_try_advisory_xact_lock(:k)"), {"k": LOCK_KEY}).scalar_one()
    if not got:
        log.info("seed_demo_skipped", reason="otro proceso esta sembrando")
        return None
    db = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        sync_reference_data(db)
        db.flush()
        existing = demo_company_id(db)
        if existing is not None:
            if sync_demo_role(db, existing):
                log.info("seed_demo_role_synced")
            db.commit()
            return None

        t0 = time.monotonic()
        set_ctx(db, RequestContext(system=True, request_id="seed-demo"))
        password = secrets.token_urlsafe(24)  # solo vive en memoria durante la carga
        op = User(
            email=DEMO_SEED_EMAIL,
            name="Operador de carga (demo)",
            password_hash=hash_password(password),
            is_active=True,
        )
        db.add(op)
        db.flush()
        set_ctx(db, RequestContext(system=True, user_id=op.id, request_id="seed-demo"))
        company = create_company(
            db,
            CompanyCreate(
                legal_name=DEMO_COMPANY_NAME, tax_id=DEMO_COMPANY_TAX_ID, base_currency="COP",
                address=AddressIn(street="Carrera 100 # 18-50, Fontibón", city="Bogotá", postal_code="110931", province="Bogotá D.C.", country_code="CO"),
                timezone="America/Bogota", locale="es-CO",
            ),
            op.id,
        )  # fmt: skip
        db.commit()

        app = create_app(get_settings().model_copy(update={"allowed_hosts": ["*"], "cors_origins": []}))

        def _get_db() -> Any:
            session = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
            try:
                yield session
                session.commit()
            except BaseException:
                session.rollback()
                raise
            finally:
                session.close()

        app.dependency_overrides[get_db] = _get_db
        client = TestClient(app, base_url="https://testserver")  # sin `with`: no se ejecuta el lifespan
        today = utcnow().astimezone(TZ).date()
        run = _Ctx(client, today, DEMO_SEED_EMAIL, password, db, company.id)
        quiet_requests.set(True)  # solo en el contexto de este hilo
        logging.getLogger("httpx").setLevel(logging.WARNING)
        run.login()
        with use_clock(run.clock):
            run.masters()
            run.plan_purchases()
            run.plan_adjustments()
            run.plan_sales()
            run.run()
            run.verify(db)
            role = run.api("POST", "/roles", {"name": DEMO_ROLE_NAME, "description": DEMO_ROLE_DESCRIPTION, "permission_codes": demo_permission_codes()}, 201)  # fmt: skip
        _finish(db, company.id, op.id, role["id"])
        db.commit()
        counts = dict(run.counts)
        log.info("seed_demo_done", seconds=round(time.monotonic() - t0, 1), **counts)
        return counts
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def _finish(db: Session, company_id: Any, operator_id: Any, role_id: Any) -> None:
    """Usuario demo (sin contrasena) como unico acceso de la empresa y baja del operador de carga."""
    set_ctx(db, RequestContext(system=True, user_id=operator_id, company_id=company_id, request_id="seed-demo"))
    demo = User(email=DEMO_EMAIL, name=DEMO_NAME, password_hash=DEMO_PASSWORD_HASH, is_active=True, locale="es-CO")
    db.add(demo)
    db.flush()
    m = Membership(company_id=company_id, user_id=demo.id, is_default=True, is_active=True)
    db.add(m)
    db.flush()
    db.add(MembershipRole(company_id=company_id, membership_id=m.id, role_id=role_id))
    op = db.get(User, operator_id)
    assert op is not None
    op.is_active = False
    op.password_hash = DEMO_PASSWORD_HASH
    db.flush()
    auth_service.revoke_sessions(db, operator_id)


def run_seed_demo(engine: Engine) -> dict[str, int] | None:
    """Abre una conexion y UNA transaccion, siembra y confirma. None si ya existia u otro proceso estaba sembrando."""
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            result = seed_demo(conn)
            trans.commit()
            return result
        except BaseException:
            trans.rollback()
            raise


def start_background_seed(delay: float = 5.0) -> threading.Thread:
    """Siembra la empresa demo en un hilo (arranque de la API con DEMO_ENABLED=true) sin bloquear el healthcheck."""

    def _run() -> None:
        from erp.main import _install_hooks
        from erp.shared.db import get_engine

        time.sleep(delay)
        try:
            _install_hooks()
            run_seed_demo(get_engine())
        except Exception:  # la API sigue viva; /auth/demo responde 503 hasta que el seed termine
            log.exception("seed_demo_failed")

    t = threading.Thread(target=_run, name="seed-demo", daemon=True)
    t.start()
    return t
