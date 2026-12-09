"""Agrega los routers del modulo core."""

from fastapi import APIRouter

from erp.modules.core import audit_api, auth_api, company_api, health_api, roles_api, users_api

router = APIRouter()
for _r in (
    health_api.router,
    auth_api.router,
    users_api.router,
    roles_api.router,
    company_api.router,
    audit_api.router,
):
    router.include_router(_r)
