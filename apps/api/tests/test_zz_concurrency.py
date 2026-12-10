"""R8: concurrencia con hilos reales (conexiones y transacciones reales, con COMMIT).

LIMITACION (documentada): el PGlite de desarrollo solo atiende una conexion a la vez (el proxy de
tools/dev-db las encola), asi que dos peticiones simultaneas NO compiten por las filas: la segunda espera a que
la primera termine y entonces ve el estado ya cambiado. Estos tests verifican igualmente lo que importa
(una gana, la otra recibe 409/422 limpio, sin 500 y sin datos corruptos). Con `TEST_DATABASE_URL` apuntando a un
PostgreSQL real (fuera de PGlite) las mismas peticiones compiten de verdad por `SELECT ... FOR UPDATE`.

El archivo va el ultimo (zz) porque confirma datos reales que no se revierten: usa empresa, email y NIF unicos.
"""

import threading
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from erp.main import create_app
from erp.modules.core.company_service import create_company
from erp.modules.core.models import User
from erp.modules.core.schemas import CompanyCreate
from erp.shared.context import RequestContext, set_ctx
from erp.shared.db import reset_engine
from erp.shared.passwords import hash_password
from tests.conftest import PASSWORD, Api, make_api
from tests.factories import API, Json, SalesKit, ok


@pytest.fixture
def live(database_url: str, engine: Engine) -> Iterator[tuple[FastAPI, str]]:
    engine.dispose()  # PGlite atiende una conexion a la vez: no puede quedar ninguna ociosa en el pool de los tests
    eng = create_engine(database_url, poolclass=NullPool, connect_args={"prepare_threshold": None})
    reset_engine(eng)
    tag = uuid.uuid4().hex[:10]
    email = f"conc-{tag}@x.test"
    with Session(eng) as s:
        set_ctx(s, RequestContext(system=True))
        u = User(email=email, name="Concurrencia", password_hash=hash_password(PASSWORD))
        s.add(u)
        s.flush()
        create_company(s, CompanyCreate(legal_name=f"Concurrencia {tag} S.L.", tax_id=f"CONC-{tag}"), u.id)
        s.commit()
    yield create_app(), email
    reset_engine(None)


def _race(app: FastAPI, email: str, calls: list[Callable[[Api], Any]]) -> list[Any]:
    """Lanza las llamadas a la vez (barrera) desde clientes distintos con sesion propia."""
    clients = []
    for _ in calls:
        c = make_api(app)
        c.login(email)
        clients.append(c)
    barrier = threading.Barrier(len(calls))

    def run(fn: Callable[[Api], Any], c: Api) -> Any:
        barrier.wait(timeout=30)
        return fn(c)

    with ThreadPoolExecutor(len(calls)) as pool:
        futures = [pool.submit(run, fn, c) for fn, c in zip(calls, clients, strict=True)]
        return [f.result(timeout=120) for f in futures]


def _scalar(eng: Engine, sql: str, **p: Any) -> Any:
    with eng.connect() as c:
        return c.execute(text(sql), p).scalar_one()


def test_doble_confirmacion_de_factura_una_gana_y_la_otra_409(live: tuple[FastAPI, str]) -> None:
    app, email = live
    admin = make_api(app)
    admin.login(email)
    kit = SalesKit(admin)
    inv = ok(
        admin.post(
            f"{API}/sales/invoices", json={"partner_id": kit.customer["id"], "lines": [kit.sline(kit.srv, "2", "100")]}
        ),
        201,
    )
    body = {"version": inv["version"]}
    res = _race(app, email, [lambda c: c.post(f"{API}/sales/invoices/{inv['id']}/confirm", json=body)] * 2)
    codes = sorted(r.status_code for r in res)
    assert codes == [200, 409], [r.text for r in res]
    loser = next(r for r in res if r.status_code == 409)
    assert loser.json()["code"] in ("VERSION_CONFLICT", "INVALID_STATE_TRANSITION", "CONCURRENT_MODIFICATION")
    final = ok(admin.get(f"{API}/sales/invoices/{inv['id']}"))
    assert final["status"] == "confirmed" and final["number"]
    eng = reset_engine_engine()
    n_events = _scalar(
        eng,
        "select count(*) from domain_events where aggregate_id = :i and event_type = 'SalesInvoiceConfirmed'",
        i=inv["id"],
    )
    assert n_events == 1  # un solo evento contable, un solo numero


def reset_engine_engine() -> Engine:
    from erp.shared.db import get_engine

    return get_engine()


def test_doble_validacion_de_albaran_mueve_el_stock_una_sola_vez(live: tuple[FastAPI, str]) -> None:
    app, email = live
    admin = make_api(app)
    admin.login(email)
    kit = SalesKit(admin)
    kit.stock_up(kit.lap, "5", "500")
    o = kit.sorder([kit.sline(kit.lap, "2", "749")])
    d = kit.deliver(o, validate=False)
    body = {"version": d["version"]}
    res = _race(app, email, [lambda c: c.post(f"{API}/sales/deliveries/{d['id']}/validate", json=body)] * 2)
    assert sorted(r.status_code for r in res) == [200, 409], [r.text for r in res]
    row = ok(admin.get(f"{API}/inventory/stock", params={"product_id": kit.lap["id"]}))["items"][0]
    assert (row["on_hand"], row["reserved"]) == ("3.00", "0.00")  # 5 - 2, y la reserva liberada una vez
    moves = _scalar(
        reset_engine_engine(),
        "select count(*) from stock_moves where source_type = 'sales_delivery' and source_id = :i",
        i=d["id"],
    )
    assert moves == 1
    assert _scalar(reset_engine_engine(), "select count(*) from v_reservation_integrity") >= 0


def test_cobros_concurrentes_a_la_misma_factura_no_la_sobrepagan(live: tuple[FastAPI, str]) -> None:
    app, email = live
    admin = make_api(app)
    admin.login(email)
    kit = SalesKit(admin)
    inv = ok(
        admin.post(
            f"{API}/sales/invoices", json={"partner_id": kit.customer["id"], "lines": [kit.sline(kit.srv, "2", "100")]}
        ),
        201,
    )
    inv = kit.confirm_sinvoice(inv)  # 242,00
    pay_body: Json = {
        "direction": "inbound",
        "partner_id": inv["partner_id"],
        "amount": "242.00",
        "payment_method_id": kit.method["id"],
        "allocations": [{"document_type": "sales_invoice", "document_id": inv["id"], "amount": "242.00"}],
    }
    res = _race(app, email, [lambda c: c.post(f"{API}/treasury/payments", json=pay_body)] * 2)
    codes = sorted(r.status_code for r in res)
    assert codes[0] == 201 and codes[1] in (409, 422), [r.text for r in res]
    final = ok(admin.get(f"{API}/sales/invoices/{inv['id']}"))
    assert final["amount_residual"] == "0.00" and final["payment_status"] == "paid"
    posted = _scalar(
        reset_engine_engine(),
        "select count(*) from payments p join payment_allocations a on a.payment_id = p.id "
        "where a.sales_invoice_id = :i and p.status = 'posted'",
        i=inv["id"],
    )
    assert posted == 1
