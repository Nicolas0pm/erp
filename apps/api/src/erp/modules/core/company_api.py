"""Empresa, ajustes, ejercicios y series (docs/03-api.md §1.4 y §1.5)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, UploadFile, status

from erp.modules.core import company_service as svc
from erp.modules.core.schemas import (
    CompanyCreate,
    CompanyOut,
    CompanyUpdate,
    DocumentType,
    FiscalYearIn,
    FiscalYearOut,
    LogoOut,
    SeriesIn,
    SeriesOut,
    SeriesUpdate,
    SettingsOut,
    SettingsUpdate,
)
from erp.shared.errors import AppError
from erp.shared.security import Principal, authenticated, require

router = APIRouter(tags=["company"])
Authed = Annotated[Principal, Depends(authenticated())]
CompView = Annotated[Principal, Depends(require("core.company.view"))]
CompEdit = Annotated[Principal, Depends(require("core.company.edit"))]
CompCreate = Annotated[Principal, Depends(require("core.company.create"))]


@router.get("/companies/current", response_model=CompanyOut, summary="Empresa activa")
def get_current_company(p: Authed) -> CompanyOut:
    return svc.company_out(svc.current_company(p.db, p.active_company))


@router.patch("/companies/current", response_model=CompanyOut, summary="Actualizar la empresa activa")
def update_current_company(body: CompanyUpdate, p: CompEdit) -> CompanyOut:
    return svc.update_company(p, body)


@router.put("/companies/current/logo", response_model=LogoOut, summary="Subir el logo (PNG o JPEG, max 512 KB)")
def put_logo(file: UploadFile, p: CompEdit) -> LogoOut:
    content = file.file.read(svc.LOGO_MAX_BYTES + 1)
    if len(content) > svc.LOGO_MAX_BYTES:
        raise AppError(413, "PAYLOAD_TOO_LARGE", "El logo supera 512 KB")
    return LogoOut(logo_url=svc.save_logo(p, content, file.content_type))


@router.get("/companies/current/logo", response_class=Response, summary="Descargar el logo")
def get_logo(p: Authed) -> Response:
    content, mime = svc.get_logo(p.db, p.active_company)
    return Response(
        content,
        media_type=mime,
        headers={
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
            "X-Content-Type-Options": "nosniff",
            # SVG heredados (ya no se aceptan): se descargan, nunca se renderizan en nuestro origen
            "Content-Disposition": f'{"attachment" if "svg" in mime else "inline"}; filename="logo.{"png" if mime == "image/png" else "jpg" if mime == "image/jpeg" else "svg"}"',
        },
    )


@router.get("/companies/current/settings", response_model=SettingsOut, summary="Ajustes de la empresa")
def get_company_settings(p: Authed) -> SettingsOut:
    return svc.get_settings_out(p.db, p.active_company)


@router.patch("/companies/current/settings", response_model=SettingsOut, summary="Actualizar ajustes")
def update_company_settings(body: SettingsUpdate, p: CompEdit) -> SettingsOut:
    return svc.update_settings(p, body)


@router.post(
    "/companies", response_model=CompanyOut, status_code=status.HTTP_201_CREATED, summary="Crear empresa (setup)"
)
def create_company(body: CompanyCreate, p: CompCreate) -> CompanyOut:
    return svc.company_out(svc.create_company(p.db, body, p.user.id))


@router.get("/fiscal-years", response_model=list[FiscalYearOut], summary="Ejercicios fiscales")
def list_fiscal_years(p: CompView) -> list[FiscalYearOut]:
    return svc.list_fiscal_years(p.db)


@router.post(
    "/fiscal-years", response_model=FiscalYearOut, status_code=status.HTTP_201_CREATED, summary="Crear ejercicio"
)
def create_fiscal_year(body: FiscalYearIn, p: CompEdit) -> FiscalYearOut:
    return svc.create_fiscal_year(p, body)


@router.get("/document-series", response_model=list[SeriesOut], summary="Series de numeracion")
def list_document_series(p: CompView, document_type: DocumentType | None = None) -> list[SeriesOut]:
    return svc.list_series(p.db, document_type)


@router.post("/document-series", response_model=SeriesOut, status_code=status.HTTP_201_CREATED, summary="Crear serie")
def create_document_series(body: SeriesIn, p: CompEdit) -> SeriesOut:
    return svc.create_series(p, body)


@router.patch("/document-series/{series_id}", response_model=SeriesOut, summary="Actualizar serie")
def update_document_series(series_id: uuid.UUID, body: SeriesUpdate, p: CompEdit) -> SeriesOut:
    return svc.update_series(p, series_id, body)
