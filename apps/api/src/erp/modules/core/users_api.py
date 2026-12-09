"""Rutas de usuarios (docs/03-api.md §1.2)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from fastapi.responses import StreamingResponse

from erp.modules.core import users_service as svc
from erp.modules.core.schemas import (
    CompanyRolesIn,
    PasswordResetLinkOut,
    PasswordResetRequestIn,
    UserCreate,
    UserOut,
    UserUpdate,
)
from erp.shared.csv_export import csv_response
from erp.shared.pagination import ListParams, Page, list_params
from erp.shared.schemas import VersionIn
from erp.shared.security import Principal, require

router = APIRouter(prefix="/users", tags=["users"])
Params = Annotated[ListParams, Depends(list_params)]
View = Annotated[Principal, Depends(require("core.user.view"))]
Create = Annotated[Principal, Depends(require("core.user.create"))]
Edit = Annotated[Principal, Depends(require("core.user.edit"))]
Export = Annotated[Principal, Depends(require("core.user.export"))]
RoleEdit = Annotated[Principal, Depends(require("core.role.edit"))]


@router.get("", response_model=Page[UserOut], summary="Listar usuarios de la empresa activa")
def list_users(
    p: View,
    params: Params,
    is_active: bool | None = None,
    role_id: uuid.UUID | None = None,
) -> Page[UserOut]:
    items, total = svc.list_users(p, params, is_active, role_id)
    return Page(items=items, total=total, page=params.page, page_size=params.page_size)


@router.get("/export", response_class=StreamingResponse, summary="Exportar usuarios (CSV)")
def export_users(
    p: Export, params: Params, is_active: bool | None = None, role_id: uuid.UUID | None = None
) -> StreamingResponse:
    stmt = svc.list_users_stmt(p, params, is_active, role_id)
    cols = [
        ("email", lambda u: u.email),
        ("nombre", lambda u: u.name),
        ("activo", lambda u: u.is_active),
        ("ultimo_acceso", lambda u: u.last_login_at),
    ]
    return csv_response(p.db, stmt, cols, "usuarios.csv")


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED, summary="Crear usuario")
def create_user(body: UserCreate, p: Create) -> UserOut:
    return svc.create_user(p, body)


@router.get("/{user_id}", response_model=UserOut, summary="Detalle de usuario")
def get_user(user_id: uuid.UUID, p: View) -> UserOut:
    return svc.get_user(p, user_id)


@router.patch("/{user_id}", response_model=UserOut, summary="Actualizar usuario")
def update_user(user_id: uuid.UUID, body: UserUpdate, p: Edit) -> UserOut:
    return svc.update_user(p, user_id, body)


@router.post("/{user_id}/deactivate", response_model=UserOut, summary="Desactivar usuario e invalidar sus sesiones")
def deactivate_user(user_id: uuid.UUID, body: VersionIn, p: Edit) -> UserOut:
    return svc.set_active(p, user_id, body.version, False)


@router.post("/{user_id}/activate", response_model=UserOut, summary="Activar usuario")
def activate_user(user_id: uuid.UUID, body: VersionIn, p: Edit) -> UserOut:
    return svc.set_active(p, user_id, body.version, True)


@router.post("/{user_id}/unlock", status_code=status.HTTP_204_NO_CONTENT, summary="Desbloquear usuario")
def unlock_user(user_id: uuid.UUID, p: Edit) -> Response:
    svc.unlock(p, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{user_id}/password-reset",
    response_model=PasswordResetLinkOut,
    summary="Generar enlace de restablecimiento (o enviarlo por correo si hay SMTP)",
)
def password_reset(
    user_id: uuid.UUID, body: PasswordResetRequestIn, p: Edit, background: BackgroundTasks
) -> PasswordResetLinkOut:
    queue: list[tuple[str, str]] = []
    out = svc.request_password_reset(p, user_id, body.send_email, queue)
    for email, url in queue:
        background.add_task(svc.send_reset_email, email, url)
    return out


@router.put("/{user_id}/company-roles", response_model=UserOut, summary="Asignar roles por empresa")
def set_company_roles(user_id: uuid.UUID, body: CompanyRolesIn, p: RoleEdit) -> UserOut:
    return svc.set_company_roles(p, user_id, body.assignments)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Borrar usuario sin historial")
def delete_user(user_id: uuid.UUID, p: Edit) -> Response:
    svc.delete_user(p, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
