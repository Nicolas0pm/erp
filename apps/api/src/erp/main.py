"""App factory de la API: middlewares, errores, routers y OpenAPI."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.routing import APIRoute

from erp import __version__
from erp.config import Settings, get_settings
from erp.modules.core.api import router as core_router
from erp.modules.documents.api import router as documents_router
from erp.modules.inventory.api import router as inventory_router
from erp.modules.masterdata.api import router as masterdata_router
from erp.modules.purchasing.api import router as purchasing_router
from erp.modules.reporting.api import router as reporting_router
from erp.modules.sales.api import router as sales_router
from erp.modules.treasury.api import router as treasury_router
from erp.shared.audit import install_audit
from erp.shared.body_limit import BodyLimitMiddleware
from erp.shared.db import get_engine, get_sessionmaker, reset_engine
from erp.shared.errors import ProblemDetails, install_error_handlers
from erp.shared.logging import configure_logging
from erp.shared.middleware import RequestMiddleware
from erp.shared.tenancy import install_tenancy

log = structlog.get_logger()
API_PREFIX = "/api/v1"

_PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    code: {"model": ProblemDetails, "description": desc, "content": {"application/problem+json": {}}}
    for code, desc in {
        400: "Peticion incorrecta",
        401: "No autenticado o sesion caducada",
        403: "Sin permiso o CSRF no valido",
        404: "No encontrado (tambien recursos de otra empresa)",
        409: "Conflicto (version, duplicado, estado, dependencias)",
        422: "Error de validacion",
        429: "Demasiados intentos o cuenta bloqueada",
    }.items()
}
for _v in _PROBLEM_RESPONSES.values():
    _v.pop("content", None)

_installed = False


def _install_hooks() -> None:
    global _installed
    if not _installed:
        install_tenancy()
        install_audit()
        _installed = True


def _operation_id(route: APIRoute) -> str:
    return route.name


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    s = get_settings()
    try:
        from erp.seeds.reference import sync_reference_data

        with get_sessionmaker()() as db:
            sync_reference_data(db)
            db.commit()
    except Exception as exc:  # la BD puede no estar migrada todavia: /health/ready lo reflejara
        log.warning("reference_sync_skipped", error=type(exc).__name__)
    if s.demo_enabled:
        from erp.seeds.demo import start_background_seed

        start_background_seed()  # hilo aparte: no retrasa el healthcheck; idempotente y con advisory lock
    log.info("startup", environment=s.environment, version=__version__, demo=s.demo_enabled)
    yield
    reset_engine(None)  # cierra las conexiones del pool
    log.info("shutdown")


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or get_settings()
    configure_logging(s.log_level, json_output=s.environment != "local")
    _install_hooks()
    app = FastAPI(
        title="ERP para PyME - API",
        version=__version__,
        description="Contrato: docs/03-api.md. Errores: Problem Details (RFC 9457).",
        openapi_url=f"{API_PREFIX}/openapi.json" if s.expose_openapi else None,
        docs_url=f"{API_PREFIX}/docs" if s.expose_openapi else None,
        redoc_url=None,
        lifespan=lifespan,
        generate_unique_id_function=_operation_id,
        responses=_PROBLEM_RESPONSES,
    )
    install_error_handlers(app)
    if s.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=s.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
            expose_headers=["X-Request-ID", "Retry-After"],
        )
    if s.allowed_hosts and s.allowed_hosts != ["*"]:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=s.allowed_hosts)
    app.add_middleware(BodyLimitMiddleware)  # antes de autenticar; dentro de RequestMiddleware (X-Request-ID)
    app.add_middleware(RequestMiddleware)

    for r in (
        core_router,
        masterdata_router,
        inventory_router,
        sales_router,
        reporting_router,
        purchasing_router,
        treasury_router,
        documents_router,
    ):
        app.include_router(r, prefix=API_PREFIX)
    return app


def get_app() -> FastAPI:
    return create_app()


__all__ = ["create_app", "get_app", "get_engine"]
