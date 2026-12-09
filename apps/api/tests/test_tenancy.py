"""Aislamiento entre empresas (ADR-007, RNF-SEG-006): arnes reutilizable por todos los modulos.

`ISOLATION_CASES` lista, por recurso, como crearlo en una empresa y que rutas de lectura/escritura
cuelgan de el. Un modulo nuevo anade una fila y obtiene la suite completa.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from erp.modules.masterdata.models import Partner, Product, Uom, UomCategory
from erp.shared.context import RequestContext, set_ctx
from erp.shared.tenancy import CrossTenantWrite, TenantContextMissing, tenant_sql
from tests.conftest import Api, World

API = "/api/v1"


@dataclass
class Case:
    name: str
    base: str
    create: Callable[[Api], dict]  # type: ignore[type-arg]
    list_path: str | None = None  # por defecto `base`
    detail: bool = True
    extra: list[tuple[str, str, dict]] = field(default_factory=list)  # type: ignore[type-arg]  (metodo, sufijo, cuerpo)


def _uom_for(api: Api) -> str:
    r = api.post(
        f"{API}/uom-categories",
        json={
            "name": f"Cat-{uuid.uuid4().hex[:6]}",
            "reference_uom": {"code": f"U{uuid.uuid4().hex[:5]}", "name": "u"},
        },
    )
    return str(r.json()["uoms"][0]["id"])


CASES = [
    Case(
        "clientes",
        "/customers",
        lambda a: a.post(f"{API}/customers", json={"name": "C", "tax_id": "B1"}).json(),
        extra=[
            ("PATCH", "", {"version": 1, "name": "hack"}),
            ("POST", "/deactivate", {"version": 1}),
            ("DELETE", "", {}),
        ],
    ),
    Case(
        "proveedores",
        "/suppliers",
        lambda a: a.post(f"{API}/suppliers", json={"name": "P"}).json(),
        extra=[("PATCH", "", {"version": 1, "name": "hack"})],
    ),
    Case(
        "productos",
        "/products",
        lambda a: a.post(
            f"{API}/products",
            json={"sku": "S1", "name": "p", "type": "service", "uom_id": _uom_for(a), "sale_price": "1"},
        ).json(),
        extra=[("PATCH", "", {"version": 1, "name": "hack"}), ("DELETE", "", {})],
    ),
    Case(
        "categorias",
        "/product-categories",
        lambda a: a.post(f"{API}/product-categories", json={"name": "Cat"}).json(),
        detail=False,
        extra=[("PATCH", "", {"version": 1, "name": "hack"}), ("DELETE", "", {})],
    ),
    Case(
        "impuestos",
        "/taxes",
        lambda a: a.post(f"{API}/taxes", json={"name": "IVA", "rate": "21", "scope": "sale"}).json(),
        detail=False,
        extra=[("PATCH", "", {"version": 1, "name": "hack"}), ("POST", "/deactivate", {"version": 1})],
    ),
    Case(
        "condiciones de pago",
        "/payment-terms",
        lambda a: a.post(f"{API}/payment-terms", json={"name": "T", "lines": [{"percent": "100", "days": 0}]}).json(),
        extra=[("PATCH", "", {"version": 1, "name": "hack"}), ("DELETE", "", {})],
    ),
    Case(
        "metodos de pago",
        "/payment-methods",
        lambda a: a.post(f"{API}/payment-methods", json={"name": "M", "code": "M1", "kind": "cash"}).json(),
        extra=[("PATCH", "", {"version": 1, "name": "hack"}), ("DELETE", "", {})],
    ),
    Case(
        "almacenes",
        "/inventory/warehouses",
        lambda a: a.post(f"{API}/inventory/warehouses", json={"code": "W1", "name": "W"}).json(),
        extra=[("PATCH", "", {"version": 1, "name": "hack"}), ("POST", "/deactivate", {"version": 1})],
    ),
    Case(
        "roles",
        "/roles",
        lambda a: a.post(f"{API}/roles", json={"name": "R-propio", "permission_codes": []}).json(),
        extra=[("PATCH", "", {"version": 1, "name": "hack"}), ("DELETE", "", {})],
    ),
    Case(
        "series",
        "/document-series",
        lambda a: a.post(
            f"{API}/document-series", json={"document_type": "sales_quote", "code": "PX", "prefix": "PX"}
        ).json(),
        detail=False,
        extra=[("PATCH", "", {"version": 1, "prefix": "HK"})],
    ),
]


@pytest.fixture
def two_companies(app, world: World) -> tuple[Api, Api]:  # type: ignore[no-untyped-def]
    """(api en A, api en B). El admin es Admin en ambas: cada cliente tiene su empresa activa."""
    a = Api(app, base_url="http://testserver", raise_server_exceptions=False)
    b = Api(app, base_url="http://testserver", raise_server_exceptions=False)
    a.login("admin@a.test")
    b.login("admin@a.test")
    assert b.post(f"{API}/auth/session/company", json={"company_id": str(world.company_b)}).status_code == 200
    return a, b


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_la_empresa_a_no_ve_ni_toca_los_datos_de_b(two_companies: tuple[Api, Api], case: Case) -> None:
    a, b = two_companies
    created_in_b = case.create(b)
    assert "id" in created_in_b, created_in_b
    bid = created_in_b["id"]

    def listing(api: Api) -> list[dict]:  # type: ignore[type-arg]
        body = api.get(f"{API}{case.list_path or case.base}", params={"page_size": 100}).json()
        return body["items"] if isinstance(body, dict) else body  # type: ignore[no-any-return]

    assert bid in {i["id"] for i in listing(b)}
    assert bid not in {i["id"] for i in listing(a)}  # lista
    if case.detail:
        r = a.get(f"{API}{case.base}/{bid}")
        assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"  # detalle: 404, no 403
    for method, suffix, body in case.extra:
        r = a.request(method, f"{API}{case.base}/{bid}{suffix}", json=body or None)
        assert r.status_code == 404, f"{method} {case.base}/{{id}}{suffix} de otra empresa -> {r.status_code}"
    # y B sigue intacta
    assert bid in {i["id"] for i in listing(b)}


def test_usuarios_y_auditoria_aislados(two_companies: tuple[Api, Api], world: World) -> None:
    a, b = two_companies
    assert {u["email"] for u in a.get(f"{API}/users").json()["items"]} == {"admin@a.test", "ventas@a.test"}
    assert {u["email"] for u in b.get(f"{API}/users").json()["items"]} == {"admin@a.test", "admin@b.test"}
    assert a.get(f"{API}/users/{world.admin_b.id}").status_code == 404
    b.post(f"{API}/customers", json={"name": "Secreto de B"})
    logs_a = a.get(f"{API}/audit-logs", params={"entity_type": "partner", "page_size": 100}).json()
    assert logs_a["total"] == 0
    logs_b = b.get(f"{API}/audit-logs", params={"entity_type": "partner"}).json()
    assert logs_b["total"] >= 1
    assert a.get(f"{API}/audit-logs/{logs_b['items'][0]['id']}").status_code == 404


def test_las_asignaciones_no_filtran_empresas_ajenas(two_companies: tuple[Api, Api], world: World) -> None:
    a, _ = two_companies
    admin = next(u for u in a.get(f"{API}/users").json()["items"] if u["email"] == "admin@a.test")
    # el admin pertenece a A y B y quien consulta (admin) tambien: ve ambas
    assert {x["company_id"] for x in admin["assignments"]} == {str(world.company_a), str(world.company_b)}
    s = Api(a.app, base_url="http://testserver", raise_server_exceptions=False)
    s.login("ventas@a.test")
    # un vendedor no ve /users (403), y el admin de B no ve la membresia del vendedor en A
    b_admin = Api(a.app, base_url="http://testserver", raise_server_exceptions=False)
    b_admin.login("admin@b.test")
    listed = b_admin.get(f"{API}/users").json()["items"]
    assert {u["email"] for u in listed} == {"admin@b.test", "admin@a.test"}
    me_in_b = next(u for u in listed if u["email"] == "admin@a.test")
    assert {x["company_id"] for x in me_in_b["assignments"]} == {str(world.company_b)}  # A no se revela a B


def test_mismo_nif_y_mismo_sku_en_dos_empresas(two_companies: tuple[Api, Api]) -> None:
    a, b = two_companies
    assert a.post(f"{API}/customers", json={"name": "X", "tax_id": "B12345678", "code": "C-1"}).status_code == 201
    assert b.post(f"{API}/customers", json={"name": "X", "tax_id": "B12345678", "code": "C-1"}).status_code == 201
    assert (
        a.post(f"{API}/uom-categories", json={"name": "U", "reference_uom": {"code": "UD", "name": "u"}}).status_code
        == 201
    )
    assert (
        b.post(f"{API}/uom-categories", json={"name": "U", "reference_uom": {"code": "UD", "name": "u"}}).status_code
        == 201
    )


def test_referencias_cruzadas_entre_empresas_se_rechazan(two_companies: tuple[Api, Api]) -> None:
    a, b = two_companies
    uom_b = _uom_for(b)
    r = a.post(f"{API}/products", json={"sku": "X", "name": "x", "type": "service", "uom_id": uom_b, "sale_price": "1"})
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "INVALID_REFERENCE"
    term_b = b.post(f"{API}/payment-terms", json={"name": "T", "lines": [{"percent": "100", "days": 0}]}).json()["id"]
    r = a.post(f"{API}/customers", json={"name": "x", "customer_payment_term_id": term_b})
    assert r.status_code == 422
    cat_b = b.post(f"{API}/product-categories", json={"name": "CatB"}).json()["id"]
    uom_a = _uom_for(a)
    r = a.post(
        f"{API}/products",
        json={"sku": "Y", "name": "x", "type": "service", "uom_id": uom_a, "sale_price": "1", "category_id": cat_b},
    )
    assert r.status_code == 422


# ---------------------------------------------------------------- nivel ORM y BD
def test_consulta_sin_empresa_activa_falla_en_vez_de_filtrar_datos(db: Session, world: World) -> None:
    set_ctx(db, RequestContext(user_id=world.admin.id))  # sin company_id
    with pytest.raises(TenantContextMissing):
        db.execute(select(Partner)).all()
    with pytest.raises(TenantContextMissing):
        db.execute(select(Product.id)).all()


def test_el_filtro_automatico_se_aplica_a_cualquier_consulta_del_orm(db: Session, world: World) -> None:
    set_ctx(db, RequestContext(system=True, company_id=world.company_a, user_id=world.admin.id))
    db.add(Partner(company_id=world.company_a, code="C-A", name="de A", is_customer=True))
    set_ctx(db, RequestContext(system=True, company_id=world.company_b, user_id=world.admin.id))
    db.add(Partner(company_id=world.company_b, code="C-B", name="de B", is_customer=True))
    db.flush()
    set_ctx(db, RequestContext(company_id=world.company_a, user_id=world.admin.id))
    assert [p.code for p in db.execute(select(Partner)).scalars()] == ["C-A"]
    assert db.execute(select(Partner).where(Partner.code == "C-B")).first() is None
    from sqlalchemy import func

    assert db.execute(select(func.count()).select_from(Partner)).scalar_one() == 1
    # con skip_tenant (uso explicito y reservado a auth/sistema) se ven las dos
    assert db.execute(select(func.count()).select_from(Partner).execution_options(skip_tenant=True)).scalar_one() == 2


def test_company_id_se_asigna_solo_y_no_se_puede_escribir_en_otra_empresa(db: Session, world: World) -> None:
    set_ctx(db, RequestContext(company_id=world.company_a, user_id=world.admin.id))
    p = Partner(code="C-X", name="x", is_customer=True)  # sin company_id
    db.add(p)
    db.flush()
    assert p.company_id == world.company_a
    db.add(Partner(company_id=world.company_b, code="C-Y", name="y", is_customer=True))
    with pytest.raises(CrossTenantWrite):
        db.flush()


def test_helper_tenant_sql_exige_empresa() -> None:
    assert tenant_sql(uuid.UUID(int=1)) == {"company_id": uuid.UUID(int=1)}
    with pytest.raises(TenantContextMissing):
        tenant_sql(None)


def test_la_bd_impide_referencias_cruzadas_con_fks_compuestas(db: Session, world: World) -> None:
    set_ctx(db, RequestContext(system=True, company_id=world.company_b, user_id=world.admin.id))
    cat = UomCategory(company_id=world.company_b, name="CatB")
    db.add(cat)
    db.flush()
    uom_b = Uom(company_id=world.company_b, category_id=cat.id, code="UB", name="UB", ratio=1, is_reference=True)
    db.add(uom_b)
    db.flush()
    set_ctx(db, RequestContext(system=True, company_id=world.company_a, user_id=world.admin.id))
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(Product(company_id=world.company_a, sku="CROSS", name="x", type="service", uom_id=uom_b.id))
        db.flush()
    with pytest.raises((DBAPIError, IntegrityError)):
        with db.begin_nested():
            db.execute(
                text(
                    "insert into role_permissions (company_id, role_id, permission_code) select :b, id, 'core.user.view' from roles where company_id = :a limit 1"
                ),
                {"a": world.company_a, "b": world.company_b},
            )
