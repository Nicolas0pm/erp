"""Auditoria append-only en la misma transaccion (S1.5) y numeracion sin saltos (S1.6)."""

import threading
import uuid
from datetime import date

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from erp.modules.core.models import AuditLog, DocumentSeries
from erp.modules.core.schemas import CompanyCreate
from erp.shared.clock import utcnow
from erp.shared.context import RequestContext, set_ctx
from erp.shared.errors import AppError
from erp.shared.numbering import next_document_number
from tests.conftest import Api, World

API = "/api/v1"
TODAY = date.today()


def _logs(db: Session, **where: object) -> list[AuditLog]:
    q = select(AuditLog).order_by(AuditLog.occurred_at, AuditLog.id)
    for k, v in where.items():
        q = q.where(getattr(AuditLog, k) == v)
    return list(db.execute(q).scalars())


# ---------------------------------------------------------------- auditoria
def test_crear_y_modificar_genera_diff_antiguo_nuevo(admin_api: Api, db: Session, world: World) -> None:
    u = admin_api.post(
        f"{API}/users",
        json={
            "email": "aud@a.test",
            "name": "Aud",
            "password": "Clave-inicial-segura-1",
            "assignments": [{"company_id": str(world.company_a), "role_ids": []}],
        },
    ).json()
    admin_api.patch(f"{API}/users/{u['id']}", json={"version": 1, "name": "Aud Nuevo"})
    rows = _logs(db, entity_id=uuid.UUID(u["id"]), entity_type="user")
    assert [r.action for r in rows] == ["create", "update"]
    assert rows[0].changes["email"] == [None, "aud@a.test"] and rows[0].user_id == world.admin.id
    assert rows[1].changes == {"name": ["Aud", "Aud Nuevo"]}
    assert rows[1].request_id and rows[1].company_id == world.company_a
    flat = str([r.changes for r in rows])
    assert "Clave-inicial-segura-1" not in flat and "argon2" not in flat  # el hash va enmascarado
    assert rows[0].changes["password_hash"] == [None, "***"]


def test_auditoria_de_hijas_con_entidad_padre(admin_api: Api, db: Session) -> None:
    c = admin_api.post(
        f"{API}/customers",
        json={
            "name": "C",
            "addresses": [
                {"type": "billing", "street": "Calle 1", "city": "Madrid", "country_code": "ES", "is_default": True}
            ],
        },
    ).json()
    rows = _logs(db, entity_type="partner_address")
    assert rows and rows[0].parent_entity_type == "partner" and str(rows[0].parent_entity_id) == c["id"]
    byparent = admin_api.get(f"{API}/audit-logs", params={"parent_entity_id": c["id"]}).json()
    assert byparent["total"] == 1 and byparent["items"][0]["entity_type"] == "partner_address"
    bank = admin_api.patch(
        f"{API}/customers/{c['id']}",
        json={"version": 1, "bank_accounts": [{"iban": "ES9121000418450200051332", "is_default": True}]},
    ).json()
    assert bank["bank_accounts"]
    iban_log = _logs(db, entity_type="partner_bank_account")[0]
    assert iban_log.changes["iban"] == [None, "***"]  # datos bancarios enmascarados


def test_borrado_se_audita_con_los_valores_previos(admin_api: Api, db: Session) -> None:
    t = admin_api.post(f"{API}/payment-methods", json={"name": "Borrable", "code": "BRR", "kind": "cash"}).json()
    admin_api.delete(f"{API}/payment-methods/{t['id']}")
    rows = _logs(db, entity_id=uuid.UUID(t["id"]))
    assert [r.action for r in rows] == ["create", "delete"] and rows[1].changes["name"] == ["Borrable", None]


def test_la_auditoria_se_revierte_con_la_operacion(admin_api: Api, db: Session) -> None:
    ok = admin_api.post(f"{API}/product-categories", json={"name": "Una"})
    assert ok.status_code == 201
    before = len(_logs(db, entity_type="product_category"))
    dup = admin_api.post(f"{API}/product-categories", json={"name": "una"})  # viola el indice unico
    assert dup.status_code == 409
    assert len(_logs(db, entity_type="product_category")) == before  # no queda auditoria "falsa"
    # PATCH con version vieja tampoco audita
    c = ok.json()
    admin_api.patch(f"{API}/product-categories/{c['id']}", json={"version": 1, "name": "Dos"})
    n = len(_logs(db, entity_type="product_category"))
    assert (
        admin_api.patch(f"{API}/product-categories/{c['id']}", json={"version": 1, "name": "Tres"}).status_code == 409
    )
    assert len(_logs(db, entity_type="product_category")) == n


def test_sin_cambios_reales_no_se_audita(admin_api: Api, db: Session) -> None:
    c = admin_api.post(f"{API}/customers", json={"name": "Igual"}).json()
    n = len(_logs(db, entity_type="partner"))
    admin_api.patch(f"{API}/customers/{c['id']}", json={"version": 1, "name": "Igual"})
    assert len(_logs(db, entity_type="partner", action="update")) == 0 and len(_logs(db, entity_type="partner")) == n


def test_la_bd_rechaza_update_delete_y_truncate_de_auditoria(admin_api: Api, db: Session) -> None:
    admin_api.post(f"{API}/customers", json={"name": "Para auditar"})
    for sql in ("update audit_log set action = 'hack'", "delete from audit_log", "truncate audit_log"):
        with pytest.raises(DBAPIError) as exc, db.begin_nested():
            db.execute(text(sql))
        assert getattr(exc.value.orig, "sqlstate", None) == "ERP10", sql
    part = db.execute(text("select tableoid::regclass::text from audit_log limit 1")).scalar_one()
    for sql in (f"update {part} set action = 'hack'", f"delete from {part}", f"truncate {part}"):
        with pytest.raises(DBAPIError), db.begin_nested():
            db.execute(text(sql))


def test_no_hay_endpoints_de_escritura_de_auditoria(admin_api: Api) -> None:
    some = admin_api.get(f"{API}/audit-logs").json()["items"][0]["id"]
    assert admin_api.post(f"{API}/audit-logs", json={}).status_code == 405
    assert admin_api.patch(f"{API}/audit-logs/{some}", json={}).status_code == 405
    assert admin_api.delete(f"{API}/audit-logs/{some}").status_code == 405
    assert admin_api.put(f"{API}/audit-logs/{some}", json={}).status_code == 405


def test_consulta_de_auditoria_filtros_orden_y_exportacion(admin_api: Api, client: Api, world: World) -> None:
    admin_api.post(f"{API}/customers", json={"name": "Uno"})
    admin_api.post(f"{API}/customers", json={"name": "Dos"})
    page = admin_api.get(f"{API}/audit-logs", params={"entity_type": "partner", "action": "create"}).json()
    assert (
        page["total"] == 2 and page["items"][0]["occurred_at"] >= page["items"][1]["occurred_at"]
    )  # -occurred_at por defecto
    assert page["items"][0]["user"]["name"] == "Admin A" and page["items"][0]["changes"]["name"] == [None, "Dos"]
    one = admin_api.get(f"{API}/audit-logs/{page['items'][0]['id']}").json()
    assert one["entity_type"] == "partner"
    today = utcnow().date().isoformat()
    assert (
        admin_api.get(
            f"{API}/audit-logs", params={"date_from": today, "date_to": today, "entity_type": "partner"}
        ).json()["total"]
        == 2
    )
    assert admin_api.get(f"{API}/audit-logs", params={"date_to": "2000-01-01"}).json()["total"] == 0
    assert admin_api.get(f"{API}/audit-logs", params={"user_id": str(world.seller.id)}).json()["total"] == 0
    assert admin_api.get(f"{API}/audit-logs", params={"sort": "id"}).status_code == 400
    csv = admin_api.get(f"{API}/audit-logs/export", params={"entity_type": "partner"})
    assert csv.status_code == 200 and csv.text.lstrip("﻿").startswith("fecha;usuario_id;entidad")
    client.login("ventas@a.test")
    assert client.get(f"{API}/audit-logs").status_code == 403
    assert client.get(f"{API}/audit-logs/export").status_code == 403


# ---------------------------------------------------------------- numeracion
@pytest.fixture
def ctx(db: Session, world: World) -> Session:
    set_ctx(db, RequestContext(company_id=world.company_a, user_id=world.admin.id))
    return db


def test_numeracion_consecutiva_y_formato(ctx: Session) -> None:
    nums = [next_document_number(ctx, "sales_invoice", TODAY).number for _ in range(3)]
    assert nums == [f"FV-{TODAY.year}-000{i}" for i in (1, 2, 3)]
    assert [next_document_number(ctx, "sales_quote", TODAY).number_seq for _ in range(2)] == [
        1,
        2,
    ]  # series independientes


def test_el_numero_no_se_consume_si_la_transaccion_falla(ctx: Session) -> None:
    assert next_document_number(ctx, "sales_invoice", TODAY).number_seq == 1
    with pytest.raises(RuntimeError), ctx.begin_nested():
        assert next_document_number(ctx, "sales_invoice", TODAY).number_seq == 2
        raise RuntimeError("falla la confirmacion")
    assert next_document_number(ctx, "sales_invoice", TODAY).number_seq == 2  # sin huecos


def test_serie_por_defecto_prefijo_y_relleno(ctx: Session, admin_api: Api) -> None:
    admin_api.post(
        f"{API}/document-series",
        json={"document_type": "sales_invoice", "code": "RECT", "prefix": "R", "padding": 6, "is_default": True},
    )
    n = next_document_number(ctx, "sales_invoice", TODAY)
    assert n.number == f"R-{TODAY.year}-000001"
    other = ctx.execute(select(DocumentSeries).where(DocumentSeries.code == "FV")).scalar_one()
    assert next_document_number(ctx, "sales_invoice", TODAY, series_id=other.id).number == f"FV-{TODAY.year}-0001"


def test_ejercicio_por_fecha_y_sin_ejercicio_abierto(ctx: Session, admin_api: Api) -> None:
    with pytest.raises(AppError) as e:
        next_document_number(ctx, "sales_invoice", date(1999, 6, 1))
    assert e.value.status == 409 and e.value.code == "NO_OPEN_FISCAL_YEAR"
    admin_api.post(f"{API}/fiscal-years", json={"code": "2099", "start_date": "2099-01-01", "end_date": "2099-12-31"})
    assert next_document_number(ctx, "sales_invoice", date(2099, 3, 1)).number == "FV-2099-0001"
    assert next_document_number(ctx, "sales_invoice", TODAY).number == f"FV-{TODAY.year}-0001"  # contador por ejercicio


def test_fecha_no_anterior_a_la_ultima_factura(ctx: Session) -> None:
    next_document_number(ctx, "sales_invoice", date(TODAY.year, 3, 10), enforce_date_order=True)
    with pytest.raises(AppError) as e:
        next_document_number(ctx, "sales_invoice", date(TODAY.year, 3, 9), enforce_date_order=True)
    assert e.value.code == "DATE_BEFORE_LAST_INVOICE" and e.value.status == 409
    assert next_document_number(ctx, "sales_invoice", date(TODAY.year, 3, 10), enforce_date_order=True).number_seq == 2
    # sin la regla (otros documentos) no se exige
    assert next_document_number(ctx, "sales_order", date(TODAY.year, 3, 9)).number_seq == 1


def test_serie_inexistente_o_inactiva(ctx: Session, admin_api: Api) -> None:
    s = admin_api.get(f"{API}/document-series", params={"document_type": "sales_delivery"}).json()[0]
    admin_api.patch(f"{API}/document-series/{s['id']}", json={"version": s["version"], "is_active": False})
    with pytest.raises(AppError) as e:
        next_document_number(ctx, "sales_delivery", TODAY)
    assert e.value.code == "SERIES_NOT_FOUND"


def test_numeracion_independiente_por_empresa(db: Session, world: World) -> None:
    set_ctx(db, RequestContext(company_id=world.company_a, user_id=world.admin.id))
    next_document_number(db, "sales_invoice", TODAY)
    next_document_number(db, "sales_invoice", TODAY)
    set_ctx(db, RequestContext(company_id=world.company_b, user_id=world.admin.id))
    assert next_document_number(db, "sales_invoice", TODAY).number_seq == 1


def test_numeracion_sin_empresa_activa_falla(db: Session) -> None:
    from erp.shared.tenancy import TenantContextMissing

    set_ctx(db, RequestContext())
    with pytest.raises(TenantContextMissing):
        next_document_number(db, "sales_invoice", TODAY)


def test_20_hilos_confirmando_producen_numeros_consecutivos_sin_huecos(engine: Engine) -> None:
    """20 hilos numeran contra la misma serie con commits reales.

    NOTA (PGlite): el servidor solo admite una conexion a la vez, asi que las transacciones se serializan
    antes de llegar a `SELECT ... FOR UPDATE`; el test comprueba unicidad y ausencia de huecos con commits
    reales, pero NO ejercita la contencion de bloqueo de filas. En PostgreSQL real (TEST_DATABASE_URL) si.
    """
    from erp.modules.core.company_service import create_company
    from erp.modules.core.models import User
    from erp.shared.passwords import hash_password

    suffix = uuid.uuid4().hex[:8]
    with Session(engine) as s:
        set_ctx(s, RequestContext(system=True))
        user = User(email=f"hilos-{suffix}@x.test", name="H", password_hash=hash_password("Clave-segura-123"))
        s.add(user)
        s.flush()
        company = create_company(s, CompanyCreate(legal_name="Hilos", tax_id=f"H-{suffix}"), user.id)
        cid, uid = company.id, user.id
        s.commit()

    eng = engine  # misma conexion unica de PGlite: otra abierta a la vez bloquearia el servidor
    results: list[int] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def worker(fail: bool) -> None:
        try:
            with Session(eng) as s:
                set_ctx(s, RequestContext(company_id=cid, user_id=uid))
                n = next_document_number(s, "sales_invoice", TODAY, enforce_date_order=True)
                if fail:
                    s.rollback()  # confirmacion fallida: no consume numero
                    return
                s.commit()
                with lock:
                    results.append(n.number_seq)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i % 5 == 4,)) for i in range(25)]  # 20 buenos + 5 que revierten
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=300)
    assert not errors, errors
    assert sorted(results) == list(range(1, 21))  # consecutivos, sin duplicados ni huecos pese a los 5 rollbacks
