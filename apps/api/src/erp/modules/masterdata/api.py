"""Agrega los routers de maestros."""

from fastapi import APIRouter

from erp.modules.masterdata import masters_api, partners_api, products_api

router = APIRouter()
for _r in (partners_api.router, products_api.router, masters_api.router):
    router.include_router(_r)
