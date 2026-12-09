"""Unidades, impuestos, monedas, condiciones y metodos de pago (docs/03-api.md §2.3 a §2.6)."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from erp.modules.masterdata import masters_service as svc
from erp.modules.masterdata.schemas import (
    CurrencyEnabledIn,
    CurrencyOut,
    InstallmentOut,
    PaymentMethodCreate,
    PaymentMethodOut,
    PaymentMethodPatch,
    PaymentTermCreate,
    PaymentTermOut,
    PaymentTermPatch,
    RateIn,
    RateOnOut,
    RateOut,
    TaxIn,
    TaxOut,
    TaxPatch,
    TaxScope,
    UomCategoryCreate,
    UomCategoryOut,
    UomCreate,
    UomOut,
    UomUpdate,
)
from erp.shared.errors import unprocessable
from erp.shared.pagination import ListParams, Page, list_params
from erp.shared.schemas import VersionIn
from erp.shared.security import Principal, require

router = APIRouter(tags=["masterdata"])
Params = Annotated[ListParams, Depends(list_params)]


def _p(code: str) -> object:
    return Depends(require(code))


Uom_V = Annotated[Principal, _p("masterdata.uom.view")]
Uom_C = Annotated[Principal, _p("masterdata.uom.create")]
Uom_E = Annotated[Principal, _p("masterdata.uom.edit")]
Tax_V = Annotated[Principal, _p("masterdata.tax.view")]
Tax_C = Annotated[Principal, _p("masterdata.tax.create")]
Tax_E = Annotated[Principal, _p("masterdata.tax.edit")]
Cur_V = Annotated[Principal, _p("masterdata.currency.view")]
Cur_E = Annotated[Principal, _p("masterdata.currency.edit")]
Term_V = Annotated[Principal, _p("masterdata.payment_term.view")]
Term_C = Annotated[Principal, _p("masterdata.payment_term.create")]
Term_E = Annotated[Principal, _p("masterdata.payment_term.edit")]
Meth_V = Annotated[Principal, _p("masterdata.payment_method.view")]
Meth_C = Annotated[Principal, _p("masterdata.payment_method.create")]
Meth_E = Annotated[Principal, _p("masterdata.payment_method.edit")]
NO_CONTENT = status.HTTP_204_NO_CONTENT


# ---------------------------------------------------------------- unidades
@router.get("/uom-categories", response_model=list[UomCategoryOut], summary="Categorias de unidades con sus unidades")
def list_uom_categories(p: Uom_V) -> list[UomCategoryOut]:
    return svc.list_uom_categories(p.db)


@router.post(
    "/uom-categories",
    response_model=UomCategoryOut,
    status_code=201,
    summary="Crear categoria con su unidad de referencia",
)
def create_uom_category(body: UomCategoryCreate, p: Uom_C) -> UomCategoryOut:
    return svc.create_uom_category(p, body)


@router.post("/uoms", response_model=UomOut, status_code=201, summary="Crear unidad")
def create_uom(body: UomCreate, p: Uom_C) -> UomOut:
    return svc.create_uom(p, body)


@router.patch("/uoms/{uom_id}", response_model=UomOut, summary="Actualizar unidad")
def update_uom(uom_id: uuid.UUID, body: UomUpdate, p: Uom_E) -> UomOut:
    return svc.update_uom(p, uom_id, body)


@router.delete("/uoms/{uom_id}", status_code=NO_CONTENT, summary="Borrar unidad sin uso")
def delete_uom(uom_id: uuid.UUID, p: Uom_E) -> Response:
    svc.delete_uom(p, uom_id)
    return Response(status_code=NO_CONTENT)


# ---------------------------------------------------------------- impuestos
@router.get("/taxes", response_model=list[TaxOut], summary="Impuestos")
def list_taxes(
    p: Tax_V, scope: TaxScope | None = None, is_active: bool | None = None, valid_on: date | None = None
) -> list[TaxOut]:
    return svc.list_taxes(p.db, scope, is_active, valid_on)


@router.post("/taxes", response_model=TaxOut, status_code=201, summary="Crear impuesto")
def create_tax(body: TaxIn, p: Tax_C) -> TaxOut:
    return svc.create_tax(p, body)


@router.patch("/taxes/{tax_id}", response_model=TaxOut, summary="Actualizar impuesto")
def update_tax(tax_id: uuid.UUID, body: TaxPatch, p: Tax_E) -> TaxOut:
    return svc.update_tax(p, tax_id, body)


@router.post("/taxes/{tax_id}/deactivate", response_model=TaxOut, summary="Desactivar impuesto")
def deactivate_tax(tax_id: uuid.UUID, body: VersionIn, p: Tax_E) -> TaxOut:
    return svc.set_tax_active(p, tax_id, body.version, False)


@router.post("/taxes/{tax_id}/activate", response_model=TaxOut, summary="Activar impuesto")
def activate_tax(tax_id: uuid.UUID, body: VersionIn, p: Tax_E) -> TaxOut:
    return svc.set_tax_active(p, tax_id, body.version, True)


# ---------------------------------------------------------------- monedas
@router.get("/currencies", response_model=list[CurrencyOut], summary="Monedas y su estado en la empresa")
def list_currencies(p: Cur_V, enabled_only: bool = False) -> list[CurrencyOut]:
    return svc.list_currencies(p, enabled_only)


@router.put("/currencies/{code}/enabled", status_code=NO_CONTENT, summary="Habilitar o deshabilitar una moneda")
def set_currency_enabled(code: str, body: CurrencyEnabledIn, p: Cur_E) -> Response:
    svc.set_currency_enabled(p, code.upper(), body.enabled)
    return Response(status_code=NO_CONTENT)


@router.get("/currencies/{code}/rates", response_model=Page[RateOut], summary="Tipos de cambio")
def list_currency_rates(
    code: str, p: Cur_V, params: Params, date_from: date | None = None, date_to: date | None = None
) -> Page[RateOut]:
    items, total = svc.list_rates(p, code.upper(), params, date_from, date_to)
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.post("/currencies/{code}/rates", response_model=RateOut, status_code=201, summary="Registrar tipo de cambio")
def create_currency_rate(code: str, body: RateIn, p: Cur_E) -> RateOut:
    return svc.create_rate(p, code.upper(), body)


@router.get("/currencies/{code}/rate-on", response_model=RateOnOut, summary="Tipo vigente en una fecha")
def currency_rate_on(code: str, p: Cur_V, date: date) -> RateOnOut:
    return svc.rate_on(p, code.upper(), date)


# ---------------------------------------------------------------- condiciones de pago
@router.get("/payment-terms", response_model=list[PaymentTermOut], summary="Condiciones de pago")
def list_payment_terms(p: Term_V) -> list[PaymentTermOut]:
    return svc.list_terms(p.db)


@router.post("/payment-terms", response_model=PaymentTermOut, status_code=201, summary="Crear condicion de pago")
def create_payment_term(body: PaymentTermCreate, p: Term_C) -> PaymentTermOut:
    return svc.create_term(p, body)


@router.get("/payment-terms/{term_id}", response_model=PaymentTermOut, summary="Detalle de condicion de pago")
def get_payment_term(term_id: uuid.UUID, p: Term_V) -> PaymentTermOut:
    return svc.get_term(p.db, term_id)


@router.patch("/payment-terms/{term_id}", response_model=PaymentTermOut, summary="Actualizar condicion de pago")
def update_payment_term(term_id: uuid.UUID, body: PaymentTermPatch, p: Term_E) -> PaymentTermOut:
    return svc.update_term(p, term_id, body)


@router.delete("/payment-terms/{term_id}", status_code=NO_CONTENT, summary="Borrar condicion de pago")
def delete_payment_term(term_id: uuid.UUID, p: Term_E) -> Response:
    svc.delete_term(p, term_id)
    return Response(status_code=NO_CONTENT)


@router.get("/payment-terms/{term_id}/simulate", response_model=list[InstallmentOut], summary="Simular vencimientos")
def simulate_payment_term(
    term_id: uuid.UUID, p: Term_V, date: date, amount: Annotated[str, Query(pattern=r"^\d+(\.\d+)?$")]
) -> list[InstallmentOut]:
    value = Decimal(amount)
    if value <= 0:
        raise unprocessable("amount", "MUST_BE_POSITIVE")
    return svc.simulate_term(p.db, term_id, date, value)


# ---------------------------------------------------------------- metodos de pago
@router.get("/payment-methods", response_model=list[PaymentMethodOut], summary="Metodos de pago")
def list_payment_methods(p: Meth_V) -> list[PaymentMethodOut]:
    return svc.list_methods(p.db)


@router.post("/payment-methods", response_model=PaymentMethodOut, status_code=201, summary="Crear metodo de pago")
def create_payment_method(body: PaymentMethodCreate, p: Meth_C) -> PaymentMethodOut:
    return svc.create_method(p, body)


@router.get("/payment-methods/{method_id}", response_model=PaymentMethodOut, summary="Detalle de metodo de pago")
def get_payment_method(method_id: uuid.UUID, p: Meth_V) -> PaymentMethodOut:
    return svc.get_method(p.db, method_id)


@router.patch("/payment-methods/{method_id}", response_model=PaymentMethodOut, summary="Actualizar metodo de pago")
def update_payment_method(method_id: uuid.UUID, body: PaymentMethodPatch, p: Meth_E) -> PaymentMethodOut:
    return svc.update_method(p, method_id, body)


@router.delete("/payment-methods/{method_id}", status_code=NO_CONTENT, summary="Borrar metodo de pago")
def delete_payment_method(method_id: uuid.UUID, p: Meth_E) -> Response:
    svc.delete_method(p, method_id)
    return Response(status_code=NO_CONTENT)
