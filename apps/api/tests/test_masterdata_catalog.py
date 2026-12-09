"""Productos, categorias, unidades, impuestos (RF-MAE-004..007)."""

import uuid

from tests.conftest import Api, World

API = "/api/v1"


def _uom(api: Api, code: str = "UD") -> dict:  # type: ignore[type-arg]
    r = api.post(
        f"{API}/uom-categories",
        json={"name": f"Cat {code}", "reference_uom": {"code": code, "name": "Unidad", "rounding": "1"}},
    )
    assert r.status_code == 201, r.text
    return r.json()["uoms"][0]  # type: ignore[no-any-return]


def _tax(api: Api, scope: str = "sale", name: str = "IVA 21%", rate: str = "21") -> dict:  # type: ignore[type-arg]
    r = api.post(f"{API}/taxes", json={"name": name, "rate": rate, "scope": scope})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def _product(api: Api, uom: dict, **kw: object) -> dict:  # type: ignore[type-arg]
    body = {
        "sku": "LAP-001",
        "name": "Portatil",
        "type": "storable",
        "uom_id": uom["id"],
        "sale_price": "749.00",
        "standard_cost": "520",
        **kw,
    }
    r = api.post(f"{API}/products", json=body)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


# ---------------------------------------------------------------- unidades
def test_unidades_categoria_con_referencia_y_derivadas(admin_api: Api) -> None:
    ref = _uom(admin_api)
    assert ref["is_reference"] and ref["ratio"] == "1.00"
    box = admin_api.post(
        f"{API}/uoms",
        json={"category_id": ref["category_id"], "code": "CJ12", "name": "Caja 12", "ratio": "12", "rounding": "1"},
    )
    assert box.status_code == 201 and box.json()["ratio"] == "12.00"
    cats = admin_api.get(f"{API}/uom-categories").json()
    assert [u["code"] for u in cats[0]["uoms"]] == ["UD", "CJ12"]
    assert (
        admin_api.post(
            f"{API}/uoms", json={"category_id": ref["category_id"], "code": "CJ12", "name": "x", "ratio": "2"}
        ).json()["code"]
        == "DUPLICATE"
    )
    assert (
        admin_api.post(
            f"{API}/uoms", json={"category_id": ref["category_id"], "code": "Z", "name": "x", "ratio": "0"}
        ).status_code
        == 422
    )
    assert (
        admin_api.post(
            f"{API}/uoms", json={"category_id": ref["category_id"], "code": "Z", "name": "x", "ratio": 2}
        ).status_code
        == 422
    )


def test_ratio_bloqueado_si_la_unidad_se_ha_usado(admin_api: Api) -> None:
    ref = _uom(admin_api)
    box = admin_api.post(
        f"{API}/uoms", json={"category_id": ref["category_id"], "code": "CJ", "name": "Caja", "ratio": "6"}
    ).json()
    ok = admin_api.patch(f"{API}/uoms/{box['id']}", json={"version": 1, "ratio": "10"})
    assert ok.status_code == 200 and ok.json()["ratio"] == "10.00"
    _product(admin_api, box)
    locked = admin_api.patch(f"{API}/uoms/{box['id']}", json={"version": 2, "ratio": "12"})
    assert locked.status_code == 409 and locked.json()["code"] == "UOM_IN_USE"
    assert admin_api.patch(f"{API}/uoms/{box['id']}", json={"version": 2, "name": "Caja grande"}).status_code == 200
    ref_ratio = admin_api.patch(f"{API}/uoms/{ref['id']}", json={"version": 1, "ratio": "2"})
    assert ref_ratio.status_code == 422
    assert admin_api.delete(f"{API}/uoms/{box['id']}").json()["code"] == "HAS_DEPENDENCIES"
    assert admin_api.delete(f"{API}/uoms/{ref['id']}").status_code == 409  # la referencia con mas unidades


# ---------------------------------------------------------------- impuestos
def test_impuestos_crud_vigencia_y_tasa_bloqueada(admin_api: Api) -> None:
    iva = _tax(admin_api)
    assert iva["rate"] == "21.00" and iva["valid_from"] == "2000-01-01" and iva["is_active"]
    assert (
        admin_api.post(f"{API}/taxes", json={"name": "IVA 21%", "rate": "21", "scope": "sale"}).json()["code"]
        == "DUPLICATE"
    )
    _tax(admin_api, "purchase", "IVA soportado 21%")
    _tax(admin_api, "purchase", "Retencion IRPF 15%", "-15")
    assert admin_api.post(f"{API}/taxes", json={"name": "Raro", "rate": "101", "scope": "sale"}).status_code == 422
    assert len(admin_api.get(f"{API}/taxes", params={"scope": "purchase"}).json()) == 2
    nuevo = admin_api.post(
        f"{API}/taxes", json={"name": "IVA 21%", "rate": "22", "scope": "sale", "valid_from": "2027-01-01"}
    ).json()
    vigente = admin_api.get(f"{API}/taxes", params={"valid_on": "2026-06-01", "scope": "sale"}).json()
    assert [t["id"] for t in vigente] == [iva["id"]]
    assert [
        t["id"] for t in admin_api.get(f"{API}/taxes", params={"valid_on": "2027-06-01", "scope": "sale"}).json()
    ] == [iva["id"], nuevo["id"]]
    edit = admin_api.patch(f"{API}/taxes/{iva['id']}", json={"version": 1, "rate": "20"})
    assert edit.status_code == 200 and edit.json()["rate"] == "20.00"


def test_tasa_no_cambia_si_el_impuesto_se_ha_usado(admin_api: Api) -> None:
    uom = _uom(admin_api)
    iva = _tax(admin_api)
    _product(admin_api, uom, sale_tax_ids=[iva["id"]])
    r = admin_api.patch(f"{API}/taxes/{iva['id']}", json={"version": 1, "rate": "19"})
    assert r.status_code == 409 and r.json()["code"] == "TAX_IN_USE"
    assert admin_api.patch(f"{API}/taxes/{iva['id']}", json={"version": 1, "name": "IVA general"}).status_code == 200
    off = admin_api.post(f"{API}/taxes/{iva['id']}/deactivate", json={"version": 2}).json()
    assert off["is_active"] is False
    assert admin_api.get(f"{API}/taxes", params={"is_active": "true"}).json() == []


# ---------------------------------------------------------------- categorias
def test_categorias_arbol_ciclo_y_borrado(admin_api: Api) -> None:
    a = admin_api.post(f"{API}/product-categories", json={"name": "Informatica"}).json()
    b = admin_api.post(f"{API}/product-categories", json={"name": "Perifericos", "parent_id": a["id"]}).json()
    c = admin_api.post(f"{API}/product-categories", json={"name": "Teclados", "parent_id": b["id"]}).json()
    assert (a["depth"], b["depth"], c["depth"]) == (1, 2, 3)
    assert c["path"] == f"/{a['id']}/{b['id']}/{c['id']}/"
    dup = admin_api.post(f"{API}/product-categories", json={"name": "perifericos", "parent_id": a["id"]})
    assert dup.status_code == 409 and dup.json()["code"] == "DUPLICATE"
    cyc = admin_api.patch(f"{API}/product-categories/{a['id']}", json={"version": 1, "parent_id": c["id"]})
    assert cyc.status_code == 409 and cyc.json()["code"] == "CATEGORY_CYCLE"
    self_ = admin_api.patch(f"{API}/product-categories/{a['id']}", json={"version": 1, "parent_id": a["id"]})
    assert self_.status_code == 409
    # mover un subarbol reescribe rutas y profundidades
    root2 = admin_api.post(f"{API}/product-categories", json={"name": "Oficina"}).json()
    mv = admin_api.patch(f"{API}/product-categories/{b['id']}", json={"version": 1, "parent_id": root2["id"]})
    assert mv.status_code == 200 and mv.json()["depth"] == 2
    cats = {x["id"]: x for x in admin_api.get(f"{API}/product-categories").json()}
    assert cats[c["id"]]["path"] == f"/{root2['id']}/{b['id']}/{c['id']}/" and cats[c["id"]]["depth"] == 3
    unlink = admin_api.patch(f"{API}/product-categories/{b['id']}", json={"version": 2, "parent_id": None})
    assert unlink.json()["depth"] == 1 and unlink.json()["parent_id"] is None
    assert admin_api.delete(f"{API}/product-categories/{b['id']}").json()["code"] == "HAS_DEPENDENCIES"  # tiene hija
    assert admin_api.delete(f"{API}/product-categories/{c['id']}").status_code == 204


# ---------------------------------------------------------------- productos
def test_producto_crud_y_decimales_como_string(admin_api: Api) -> None:
    uom = _uom(admin_api)
    iva, iva_s = _tax(admin_api), _tax(admin_api, "purchase", "IVA soportado")
    p = _product(admin_api, uom, sale_tax_ids=[iva["id"]], purchase_tax_ids=[iva_s["id"]], barcode="8400000000017")
    assert p["sale_price"] == "749.00" and p["standard_cost"] == "520.00" and p["version"] == 1
    assert p["sale_tax_ids"] == [iva["id"]] and p["purchase_tax_ids"] == [iva_s["id"]] and p["is_active"]
    # Fase B: sin movimientos, coste medio = coste estandar y existencias a cero
    zero = {"on_hand": "0.00", "reserved": "0.00", "available": "0.00", "incoming": "0.00"}
    assert p["avg_cost"] == "520.00" and p["stock_summary"] == zero and p["created_by"]["name"] == "Admin A"
    up = admin_api.patch(
        f"{API}/products/{p['id']}",
        json={"version": 1, "name": "Portatil 14", "sale_price": "699.9", "sale_tax_ids": []},
    )
    assert up.status_code == 200 and up.json()["sale_price"] == "699.90" and up.json()["sale_tax_ids"] == []
    assert up.json()["purchase_tax_ids"] == [iva_s["id"]]
    assert (
        admin_api.patch(f"{API}/products/{p['id']}", json={"version": 1, "name": "x"}).json()["code"]
        == "VERSION_CONFLICT"
    )
    bad = admin_api.post(
        f"{API}/products", json={"sku": "X", "name": "x", "type": "storable", "uom_id": uom["id"], "sale_price": 10}
    )
    assert bad.status_code == 422
    neg = admin_api.post(
        f"{API}/products", json={"sku": "X", "name": "x", "type": "storable", "uom_id": uom["id"], "sale_price": "-1"}
    )
    assert neg.status_code == 422
    kind = admin_api.post(
        f"{API}/products", json={"sku": "X", "name": "x", "type": "raro", "uom_id": uom["id"], "sale_price": "1"}
    )
    assert kind.status_code == 422


def test_producto_duplicados_y_referencias(admin_api: Api) -> None:
    uom = _uom(admin_api)
    _product(admin_api, uom, barcode="111")
    sku = admin_api.post(
        f"{API}/products",
        json={"sku": "LAP-001", "name": "x", "type": "service", "uom_id": uom["id"], "sale_price": "1"},
    )
    assert sku.status_code == 409 and sku.json()["code"] == "DUPLICATE"
    code = admin_api.post(
        f"{API}/products",
        json={"sku": "OTRO", "name": "x", "type": "service", "uom_id": uom["id"], "sale_price": "1", "barcode": "111"},
    )
    assert code.status_code == 409 and code.json()["code"] == "DUPLICATE"
    nouom = admin_api.post(
        f"{API}/products",
        json={"sku": "N1", "name": "x", "type": "service", "uom_id": str(uuid.uuid4()), "sale_price": "1"},
    )
    assert nouom.status_code == 422 and nouom.json()["errors"][0]["field"] == "uom_id"
    nocat = admin_api.post(
        f"{API}/products",
        json={
            "sku": "N2",
            "name": "x",
            "type": "service",
            "uom_id": uom["id"],
            "sale_price": "1",
            "category_id": str(uuid.uuid4()),
        },
    )
    assert nocat.status_code == 422
    purchase_tax = _tax(admin_api, "purchase", "IVA soportado")
    scope = admin_api.post(
        f"{API}/products",
        json={
            "sku": "N3",
            "name": "x",
            "type": "service",
            "uom_id": uom["id"],
            "sale_price": "1",
            "sale_tax_ids": [purchase_tax["id"]],
        },
    )
    assert scope.status_code == 422 and scope.json()["errors"][0]["code"] == "TAX_SCOPE_MISMATCH"
    other = _uom(admin_api, "KG")
    mismatch = admin_api.post(
        f"{API}/products",
        json={
            "sku": "N4",
            "name": "x",
            "type": "service",
            "uom_id": uom["id"],
            "sale_price": "1",
            "purchase_uom_id": other["id"],
        },
    )
    assert mismatch.status_code == 422 and mismatch.json()["errors"][0]["code"] == "UOM_CATEGORY_MISMATCH"


def test_lookup_por_sku_y_codigo_de_barras(admin_api: Api) -> None:
    uom = _uom(admin_api)
    p = _product(admin_api, uom, barcode="8400000000017")
    assert admin_api.get(f"{API}/products/lookup", params={"code": "LAP-001"}).json()["id"] == p["id"]
    assert admin_api.get(f"{API}/products/lookup", params={"code": "8400000000017"}).json()["id"] == p["id"]
    assert admin_api.get(f"{API}/products/lookup", params={"code": "nada"}).status_code == 404


def test_listado_de_productos_filtros_categoria_con_descendientes_y_orden(admin_api: Api) -> None:
    uom = _uom(admin_api)
    root = admin_api.post(f"{API}/product-categories", json={"name": "Informatica"}).json()
    child = admin_api.post(f"{API}/product-categories", json={"name": "Perifericos", "parent_id": root["id"]}).json()
    other = admin_api.post(f"{API}/product-categories", json={"name": "Oficina"}).json()
    _product(admin_api, uom, sku="A-1", name="Portatil", category_id=root["id"])
    _product(admin_api, uom, sku="B-1", name="Raton", category_id=child["id"], sale_price="19.9")
    _product(admin_api, uom, sku="C-1", name="Papel", category_id=other["id"], type="consumable")
    _product(admin_api, uom, sku="D-1", name="Servicio", type="service")
    r = admin_api.get(f"{API}/products", params={"category_id": root["id"], "sort": "sku"}).json()
    assert [i["sku"] for i in r["items"]] == ["A-1", "B-1"] and r["total"] == 2
    assert (
        r["items"][1]["category_name"] == "Perifericos"
        and r["items"][1]["uom_code"] == "UD"
        and r["items"][1]["sale_price"] == "19.90"
    )
    assert admin_api.get(f"{API}/products", params={"type": "service"}).json()["total"] == 1
    assert admin_api.get(f"{API}/products", params={"q": "RATON"}).json()["total"] == 1
    assert [
        i["sku"]
        for i in admin_api.get(f"{API}/products", params={"sort": "-sale_price", "page_size": 1}).json()["items"]
    ] == ["A-1"]
    assert admin_api.get(f"{API}/products", params={"sort": "cost"}).json()["code"] == "INVALID_SORT"
    csv = admin_api.get(f"{API}/products/export", params={"type": "service"})
    assert csv.status_code == 200 and "D-1" in csv.text and "A-1" not in csv.text


def test_desactivar_activar_y_borrar_producto(admin_api: Api) -> None:
    uom = _uom(admin_api)
    p = _product(admin_api, uom)
    off = admin_api.post(f"{API}/products/{p['id']}/deactivate", json={"version": 1}).json()
    assert off["is_active"] is False
    assert admin_api.get(f"{API}/products", params={"is_active": "true"}).json()["total"] == 0
    assert admin_api.post(f"{API}/products/{p['id']}/activate", json={"version": off["version"]}).json()["is_active"]
    assert admin_api.delete(f"{API}/products/{p['id']}").status_code == 204
    assert admin_api.get(f"{API}/products/{p['id']}").status_code == 404
    assert admin_api.delete(f"{API}/product-categories/{uuid.uuid4()}").status_code == 404


def test_borrar_unidad_o_categoria_en_uso_falla_por_fk(admin_api: Api) -> None:
    uom = _uom(admin_api)
    cat = admin_api.post(f"{API}/product-categories", json={"name": "Con productos"}).json()
    _product(admin_api, uom, category_id=cat["id"])
    assert admin_api.delete(f"{API}/product-categories/{cat['id']}").json()["code"] == "HAS_DEPENDENCIES"
    assert admin_api.delete(f"{API}/uoms/{uom['id']}").json()["code"] == "HAS_DEPENDENCIES"


def test_permiso_de_vendedor_sobre_productos_y_costes(client: Api, world: World) -> None:
    client.login("ventas@a.test")
    assert client.get(f"{API}/products").status_code == 200
    assert client.get(f"{API}/taxes").status_code == 200
    assert client.post(f"{API}/taxes", json={"name": "x", "rate": "1", "scope": "sale"}).status_code == 403
    assert (
        client.post(
            f"{API}/uom-categories", json={"name": "x", "reference_uom": {"code": "a", "name": "b"}}
        ).status_code
        == 403
    )
