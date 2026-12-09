"""Rutas de roles y permisos (docs/03-api.md §1.3)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from erp.modules.core import roles_service as svc
from erp.modules.core.schemas import PermissionOut, RoleCreate, RoleOut, RoleUpdate
from erp.shared.security import Principal, require

router = APIRouter(tags=["roles"])
View = Annotated[Principal, Depends(require("core.role.view"))]
Create = Annotated[Principal, Depends(require("core.role.create"))]
Edit = Annotated[Principal, Depends(require("core.role.edit"))]


@router.get("/permissions", response_model=list[PermissionOut], summary="Catalogo de permisos")
def list_permissions(p: View) -> list[PermissionOut]:
    return svc.list_permissions(p.db)


@router.get("/roles", response_model=list[RoleOut], summary="Roles de la empresa activa")
def list_roles(p: View) -> list[RoleOut]:
    return svc.list_roles(p.db)


@router.post("/roles", response_model=RoleOut, status_code=status.HTTP_201_CREATED, summary="Crear rol")
def create_role(body: RoleCreate, p: Create) -> RoleOut:
    return svc.create_role(p, body)


@router.get("/roles/{role_id}", response_model=RoleOut, summary="Detalle de rol")
def get_role(role_id: uuid.UUID, p: View) -> RoleOut:
    return svc.get_role(p.db, role_id)


@router.patch("/roles/{role_id}", response_model=RoleOut, summary="Actualizar rol")
def update_role(role_id: uuid.UUID, body: RoleUpdate, p: Edit) -> RoleOut:
    return svc.update_role(p, role_id, body)


@router.delete("/roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Borrar rol")
def delete_role(role_id: uuid.UUID, p: Edit) -> Response:
    svc.delete_role(p, role_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
