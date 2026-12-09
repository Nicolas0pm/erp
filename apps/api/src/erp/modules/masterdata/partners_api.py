"""Clientes y proveedores (docs/03-api.md §2.1). Los dos recursos usan la entidad Partner (ADR-020)."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse

from erp.modules.masterdata import partners_service as svc
from erp.modules.masterdata.schemas import (
    PartnerIn,
    PartnerListItem,
    PartnerOut,
    PartnerPatch,
    TaxIdCheckOut,
)
from erp.shared.csv_export import csv_response
from erp.shared.pagination import ListParams, Page, list_params
from erp.shared.schemas import VersionIn
from erp.shared.security import Principal, require, require_any

router = APIRouter(tags=["partners"])
Params = Annotated[ListParams, Depends(list_params)]
Role = Literal["customer", "supplier"]

_CSV = [
    ("codigo", lambda r: r[0].code),
    ("nombre", lambda r: r[0].name),
    ("nif", lambda r: r[0].tax_id),
    ("ciudad", lambda r: r[1]),
    ("email", lambda r: r[0].email),
    ("telefono", lambda r: r[0].phone),
    ("activo", lambda r: r[0].is_active),
]


def _build(role: Role, prefix: str, perm: str, name: str) -> APIRouter:
    r = APIRouter(prefix=prefix)
    View = Annotated[Principal, Depends(require(f"masterdata.{perm}.view"))]
    Create = Annotated[Principal, Depends(require(f"masterdata.{perm}.create"))]
    Edit = Annotated[Principal, Depends(require(f"masterdata.{perm}.edit"))]
    Export = Annotated[Principal, Depends(require(f"masterdata.{perm}.export"))]
    plural = "clientes" if role == "customer" else "proveedores"

    def list_(
        p: View, params: Params, is_active: bool | None = None, salesperson_id: uuid.UUID | None = None
    ) -> Page[PartnerListItem]:
        items, total = svc.list_partners(p, role, params, is_active, salesperson_id)
        return Page(items=items, total=total, page=params.page, page_size=params.page_size)

    def export(
        p: Export, params: Params, is_active: bool | None = None, salesperson_id: uuid.UUID | None = None
    ) -> StreamingResponse:
        return csv_response(
            p.db, svc.export_stmt(role, params, is_active, salesperson_id), _CSV, f"{plural}.csv", scalars=False
        )

    def create(body: PartnerIn, p: Create) -> PartnerOut:
        return svc.create_partner(p, body, role)

    def get(partner_id: uuid.UUID, p: View) -> PartnerOut:
        return svc.get_partner(p, partner_id, role)

    def patch(partner_id: uuid.UUID, body: PartnerPatch, p: Edit) -> PartnerOut:
        return svc.update_partner(p, partner_id, body, role)

    def deactivate(partner_id: uuid.UUID, body: VersionIn, p: Edit) -> PartnerOut:
        return svc.set_active(p, partner_id, body.version, False, role)

    def activate(partner_id: uuid.UUID, body: VersionIn, p: Edit) -> PartnerOut:
        return svc.set_active(p, partner_id, body.version, True, role)

    def delete(partner_id: uuid.UUID, p: Edit) -> Response:
        svc.delete_partner(p, partner_id, role)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # nombres unicos de operacion (el cliente Orval los usa como nombre de funcion)
    for fn, op in ((list_, "list"), (export, "export"), (create, "create"), (get, "get"), (patch, "update"),
                   (deactivate, "deactivate"), (activate, "activate"), (delete, "delete")):  # fmt: skip
        fn.__name__ = f"{op}_{plural}" if op in {"list", "export"} else f"{op}_{role}"
    r.get("", response_model=Page[PartnerListItem], summary=f"Listar {plural}")(list_)
    r.get("/export", response_class=StreamingResponse, summary=f"Exportar {plural} (CSV)")(export)
    r.post("", response_model=PartnerOut, status_code=201, summary=f"Crear {name}")(create)
    r.get("/{partner_id}", response_model=PartnerOut, summary=f"Detalle de {name}")(get)
    r.patch("/{partner_id}", response_model=PartnerOut, summary=f"Actualizar {name}")(patch)
    r.post("/{partner_id}/deactivate", response_model=PartnerOut, summary=f"Desactivar {name}")(deactivate)
    r.post("/{partner_id}/activate", response_model=PartnerOut, summary=f"Activar {name}")(activate)
    r.delete("/{partner_id}", status_code=204, summary=f"Borrar {name} sin dependencias")(delete)
    return r


router.include_router(_build("customer", "/customers", "customer", "cliente"))
router.include_router(_build("supplier", "/suppliers", "supplier", "proveedor"))

SupplierCreate = Annotated[Principal, Depends(require("masterdata.supplier.create"))]
CustomerCreate = Annotated[Principal, Depends(require("masterdata.customer.create"))]
AnyView = Annotated[Principal, Depends(require_any("masterdata.customer.view", "masterdata.supplier.view"))]


@router.post(
    "/customers/{partner_id}/enable-supplier",
    response_model=PartnerOut,
    summary="Marcar un cliente tambien como proveedor",
)
def enable_supplier(partner_id: uuid.UUID, p: SupplierCreate) -> PartnerOut:
    return svc.enable_role(p, partner_id, "customer", "supplier")


@router.post(
    "/suppliers/{partner_id}/enable-customer",
    response_model=PartnerOut,
    summary="Marcar un proveedor tambien como cliente",
)
def enable_customer(partner_id: uuid.UUID, p: CustomerCreate) -> PartnerOut:
    return svc.enable_role(p, partner_id, "supplier", "customer")


@router.get("/partners/tax-id-check", response_model=TaxIdCheckOut, summary="Buscar terceros con el mismo NIF")
def tax_id_check(
    p: AnyView, tax_id: Annotated[str, Query(min_length=1, max_length=40)], exclude_id: uuid.UUID | None = None
) -> TaxIdCheckOut:
    return svc.tax_id_check(p, tax_id, exclude_id)
