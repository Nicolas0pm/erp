"""Clientes y proveedores (RF-MAE-001/002/003/013)."""

import uuid

from tests.conftest import Api, World

API = "/api/v1"
ADDR = {
    "type": "billing",
    "street": "Calle Mayor 1",
    "city": "Madrid",
    "postal_code": "28001",
    "country_code": "ES",
    "is_default": True,
}
IBAN = "ES9121000418450200051332"


def _customer(api: Api, **kw: object) -> dict:  # type: ignore[type-arg]
    body = {"name": "Cliente Uno S.L.", "tax_id": "B12345678", "addresses": [ADDR], **kw}
    r = api.post(f"{API}/customers", json=body)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_crear_cliente_autogenera_codigo_y_devuelve_estampas(admin_api: Api) -> None:
    c1 = _customer(admin_api)
    c2 = _customer(admin_api, name="Cliente Dos", tax_id="B87654321")
    assert (c1["code"], c2["code"]) == ("C-00001", "C-00002")
    assert c1["is_customer"] and not c1["is_supplier"] and c1["version"] == 1
    assert c1["created_by"]["name"] == "Admin A" and c1["updated_by"]["name"] == "Admin A"
    assert c1["addresses"][0]["street"] == "Calle Mayor 1" and c1["addresses"][0]["id"]
    s = admin_api.post(f"{API}/suppliers", json={"name": "Proveedor Uno"}).json()
    assert s["code"] == "P-00001"


def test_codigo_explicito_duplicado_409(admin_api: Api) -> None:
    _customer(admin_api, code="CLI-1", tax_id="B1")
    r = admin_api.post(f"{API}/customers", json={"name": "Otro", "code": "CLI-1"})
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE"


def test_validacion_de_direcciones_iban_y_decimales(admin_api: Api) -> None:
    bad_addr = admin_api.post(f"{API}/customers", json={"name": "X", "addresses": [{**ADDR, "is_default": False}]})
    assert bad_addr.status_code == 422
    bad_iban = admin_api.post(
        f"{API}/customers",
        json={"name": "X", "bank_accounts": [{"iban": "ES0000000000000000000000", "is_default": True}]},
    )
    assert bad_iban.status_code == 422
    num = admin_api.post(f"{API}/customers", json={"name": "X", "credit_limit": 1000})  # number JSON rechazado
    assert num.status_code == 422 and num.json()["errors"][0]["field"] == "credit_limit"
    neg = admin_api.post(f"{API}/customers", json={"name": "X", "credit_limit": "-5"})
    assert neg.status_code == 422
    ok = admin_api.post(
        f"{API}/customers",
        json={
            "name": "X",
            "credit_limit": "1500.5",
            "bank_accounts": [{"iban": "es91 2100 0418 4502 0005 1332", "is_default": True}],
        },
    )
    assert ok.status_code == 201
    assert ok.json()["credit_limit"] == "1500.50" and ok.json()["bank_accounts"][0]["iban"] == IBAN


def test_nif_duplicado_avisa_en_modo_warn_y_bloquea_en_modo_block(admin_api: Api) -> None:
    _customer(admin_api)
    r = admin_api.post(f"{API}/customers", json={"name": "Clon", "tax_id": "b-123.456.78"})
    assert r.status_code == 201
    assert (
        r.json()["warnings"][0]["code"] == "DUPLICATE_TAX_ID"
        and r.json()["warnings"][0]["matches"][0]["code"] == "C-00001"
    )
    chk = admin_api.get(f"{API}/partners/tax-id-check", params={"tax_id": "B12345678"}).json()
    assert len(chk["matches"]) == 2
    chk = admin_api.get(
        f"{API}/partners/tax-id-check", params={"tax_id": "B12345678", "exclude_id": r.json()["id"]}
    ).json()
    assert len(chk["matches"]) == 1
    st = admin_api.get(f"{API}/companies/current/settings").json()
    up = admin_api.patch(
        f"{API}/companies/current/settings", json={"version": st["version"], "tax_id_uniqueness": "block"}
    )
    assert up.status_code in (200, 409)  # con duplicados existentes la BD rechaza el cambio a 'block'
    if up.status_code == 200:
        raise AssertionError("block no debe aceptarse con NIF duplicados")


def test_nif_en_modo_block_devuelve_409(admin_api: Api) -> None:
    st = admin_api.get(f"{API}/companies/current/settings").json()
    assert (
        admin_api.patch(
            f"{API}/companies/current/settings", json={"version": st["version"], "tax_id_uniqueness": "block"}
        ).status_code
        == 200
    )
    _customer(admin_api)
    r = admin_api.post(f"{API}/customers", json={"name": "Clon", "tax_id": "B12345678"})
    assert r.status_code == 409 and r.json()["code"] == "DUPLICATE_TAX_ID" and r.json()["matches"]


def test_patch_con_version_y_reemplazo_de_colecciones(admin_api: Api) -> None:
    c = _customer(admin_api, contacts=[{"name": "Marta", "is_primary": True}])
    delivery = {
        "type": "delivery",
        "street": "Poligono 3",
        "city": "Valencia",
        "country_code": "ES",
        "is_default": True,
    }
    billing = {**c["addresses"][0]}
    r = admin_api.patch(
        f"{API}/customers/{c['id']}",
        json={
            "version": c["version"],
            "name": "Cliente Renombrado",
            "addresses": [
                {
                    "id": billing["id"],
                    "type": "billing",
                    "street": "Calle Nueva 9",
                    "city": "Madrid",
                    "country_code": "ES",
                    "is_default": True,
                },
                delivery,
            ],
            "contacts": [],
            "bank_accounts": [{"iban": IBAN, "is_default": True}],
        },
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["name"] == "Cliente Renombrado" and out["version"] == 2
    assert {a["street"] for a in out["addresses"]} == {"Calle Nueva 9", "Poligono 3"}
    assert next(a for a in out["addresses"] if a["id"] == billing["id"])["street"] == "Calle Nueva 9"
    assert out["contacts"] == [] and out["bank_accounts"][0]["iban"] == IBAN
    stale = admin_api.patch(f"{API}/customers/{c['id']}", json={"version": 1, "name": "Tarde"})
    assert stale.status_code == 409 and stale.json()["code"] == "VERSION_CONFLICT"
    bad = admin_api.patch(
        f"{API}/customers/{c['id']}", json={"version": 2, "addresses": [{**ADDR, "id": str(uuid.uuid4())}]}
    )
    assert bad.status_code == 422 and bad.json()["errors"][0]["code"] == "INVALID_ID"


def test_cambiar_la_direccion_por_defecto_no_viola_el_indice_unico(admin_api: Api) -> None:
    c = _customer(admin_api, addresses=[ADDR, {**ADDR, "street": "Otra 2", "is_default": False}])
    a1, a2 = c["addresses"]
    swapped = [{**a1, "is_default": False}, {**a2, "is_default": True}]
    for a in swapped:
        a.pop("created_at", None)
    r = admin_api.patch(f"{API}/customers/{c['id']}", json={"version": 1, "addresses": swapped})
    assert r.status_code == 200, r.text
    assert [a["is_default"] for a in sorted(r.json()["addresses"], key=lambda x: x["id"] != a2["id"])] == [True, False]


def test_activar_desactivar_y_filtrar(admin_api: Api) -> None:
    a = _customer(admin_api)
    _customer(admin_api, name="Segundo", tax_id="B2")
    off = admin_api.post(f"{API}/customers/{a['id']}/deactivate", json={"version": 1}).json()
    assert off["is_active"] is False
    assert admin_api.get(f"{API}/customers", params={"is_active": "true"}).json()["total"] == 1
    assert admin_api.get(f"{API}/customers", params={"is_active": "false"}).json()["items"][0]["code"] == "C-00001"
    assert (
        admin_api.post(f"{API}/customers/{a['id']}/activate", json={"version": off["version"]}).json()["is_active"]
        is True
    )


def test_busqueda_orden_y_paginacion(admin_api: Api) -> None:
    for i, name in enumerate(["Zeta", "Alfa", "Beta", "Gamma"]):
        _customer(admin_api, name=f"{name} S.L.", tax_id=f"B{i}", email=f"{name.lower()}@x.test")
    page = admin_api.get(f"{API}/customers", params={"sort": "name", "page_size": 2}).json()
    assert [i["name"] for i in page["items"]] == ["Alfa S.L.", "Beta S.L."] and page["total"] == 4
    assert page["items"][0]["city"] == "Madrid"
    assert admin_api.get(f"{API}/customers", params={"q": "gamma"}).json()["total"] == 1
    assert admin_api.get(f"{API}/customers", params={"q": "%"}).json()["total"] == 0  # % se escapa
    assert admin_api.get(f"{API}/customers", params={"sort": "-code,name"}).json()["items"][0]["code"] == "C-00004"
    assert admin_api.get(f"{API}/customers", params={"sort": "nada"}).status_code == 400
    c = _customer(admin_api, name="Con ciudad", tax_id="B9")
    assert c["addresses"][0]["id"]
    row = next(i for i in admin_api.get(f"{API}/customers", params={"q": "Con ciudad"}).json()["items"])
    assert row["city"] == "Madrid"


def test_cliente_y_proveedor_son_el_mismo_tercero(admin_api: Api) -> None:
    c = _customer(admin_api)
    assert admin_api.get(f"{API}/suppliers/{c['id']}").status_code == 404  # aun no es proveedor
    s = admin_api.post(f"{API}/customers/{c['id']}/enable-supplier")
    assert s.status_code == 200 and s.json()["is_supplier"] and s.json()["code"] == "C-00001"
    assert admin_api.get(f"{API}/suppliers/{c['id']}").json()["id"] == c["id"]
    sup = admin_api.post(f"{API}/suppliers", json={"name": "Solo prov"}).json()
    back = admin_api.post(f"{API}/suppliers/{sup['id']}/enable-customer")
    assert back.json()["is_customer"] is True
    # borrar desde un rol cuando tambien tiene el otro: no se borra
    assert admin_api.delete(f"{API}/customers/{c['id']}").status_code == 409


def test_borrar_tercero_sin_dependencias(admin_api: Api) -> None:
    """Con dependencias (documentos) la BD lo impide por FK -> 409 HAS_DEPENDENCIES: se prueba al llegar S4-S6."""
    c = _customer(admin_api)
    assert admin_api.delete(f"{API}/customers/{c['id']}").status_code == 204
    assert admin_api.get(f"{API}/customers/{c['id']}").status_code == 404
    assert admin_api.delete(f"{API}/customers/{c['id']}").status_code == 404


def test_condiciones_de_pago_del_tercero_se_validan(admin_api: Api) -> None:
    r = admin_api.post(f"{API}/customers", json={"name": "X", "customer_payment_term_id": str(uuid.uuid4())})
    assert r.status_code == 422 and r.json()["errors"][0]["code"] == "INVALID_REFERENCE"
    term = admin_api.post(
        f"{API}/payment-terms", json={"name": "30 dias", "lines": [{"percent": "100", "days": 30}]}
    ).json()
    ok = admin_api.post(f"{API}/customers", json={"name": "X", "customer_payment_term_id": term["id"]})
    assert ok.status_code == 201 and ok.json()["customer_payment_term_id"] == term["id"]
    # una condicion de pago en uso no se borra
    d = admin_api.delete(f"{API}/payment-terms/{term['id']}")
    assert d.status_code == 409 and d.json()["code"] == "HAS_DEPENDENCIES"


def test_permisos_cliente_vs_proveedor(client: Api, world: World) -> None:
    client.login("ventas@a.test")
    assert client.post(f"{API}/customers", json={"name": "Del vendedor"}).status_code == 201
    assert client.post(f"{API}/suppliers", json={"name": "No puede"}).status_code == 403
    assert client.get(f"{API}/customers/export").status_code == 200
    assert client.get(f"{API}/suppliers/export").status_code == 403  # masterdata.supplier.export


def test_exportar_clientes_csv(admin_api: Api) -> None:
    _customer(admin_api, name="Con; punto y coma", tax_id="B5")
    r = admin_api.get(f"{API}/customers/export")
    assert r.status_code == 200 and r.content.startswith(b"\xef\xbb\xbf")
    lines = r.text.lstrip("﻿").splitlines()
    assert lines[0].startswith("codigo;nombre;nif") and '"Con; punto y coma"' in lines[1]
