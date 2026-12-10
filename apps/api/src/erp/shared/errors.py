"""Errores de dominio -> Problem Details (RFC 9457), arquitectura 6.5."""

import logging
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException

log = structlog.get_logger()

_TITLES: dict[int, str] = {
    400: "Peticion incorrecta",
    401: "No autenticado",
    403: "Acceso denegado",
    404: "No encontrado",
    405: "Metodo no permitido",
    409: "Conflicto",
    413: "Contenido demasiado grande",
    422: "Datos no validos",
    429: "Demasiados intentos",
    500: "Error interno",
    503: "Servicio no disponible",
}


RETRYABLE_SQLSTATES = frozenset({"40P01", "40001"})


class FieldError(BaseModel):
    field: str
    code: str
    params: dict[str, Any] = {}


class ProblemDetails(BaseModel):
    type: str
    title: str
    status: int
    code: str
    detail: str
    request_id: str | None = None
    errors: list[FieldError] | None = None


class AppError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        detail: str | None = None,
        *,
        errors: list[FieldError] | None = None,
        headers: dict[str, str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.detail = detail or _TITLES.get(status, "Error")
        self.errors = errors
        self.headers = headers or {}
        self.extra = extra or {}


def bad_request(code: str = "BAD_REQUEST", detail: str | None = None) -> AppError:
    return AppError(400, code, detail)


def unauthorized(code: str = "NOT_AUTHENTICATED", detail: str | None = None) -> AppError:
    return AppError(401, code, detail or "Se requiere iniciar sesion")


def forbidden(code: str = "PERMISSION_DENIED", detail: str | None = None) -> AppError:
    return AppError(403, code, detail or "No tienes permiso para esta accion")


def not_found(what: str = "Recurso") -> AppError:
    return AppError(404, "NOT_FOUND", f"{what} no encontrado")


def conflict(code: str, detail: str | None = None, **extra: Any) -> AppError:
    return AppError(409, code, detail, extra=extra or None)


def unprocessable(field: str, code: str, detail: str | None = None, **params: Any) -> AppError:
    return AppError(
        422,
        "VALIDATION_ERROR",
        detail or "Hay un error en el formulario",
        errors=[FieldError(field=field, code=code, params=params)],
    )


def version_conflict(current: int) -> AppError:
    return AppError(
        409,
        "VERSION_CONFLICT",
        "El registro ha cambiado desde que lo cargaste",
        extra={"current_version": current},
    )


def _problem(request: Request, status: int, code: str, detail: str, **kw: Any) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://erp.local/problems/{code.lower().replace('_', '-')}",
        "title": _TITLES.get(status, "Error"),
        "status": status,
        "code": code,
        "detail": detail,
        "request_id": getattr(request.state, "request_id", None),
    }
    body.update({k: v for k, v in kw.items() if v is not None})
    return JSONResponse(body, status_code=status, media_type="application/problem+json")


def _loc_to_field(loc: tuple[Any, ...]) -> str:
    parts = [p for p in loc if p not in ("body", "query", "path", "header")]
    out = ""
    for p in parts:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else str(p))
    return out or "body"


def _pyd_code(err: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    t = str(err.get("type", "invalid"))
    ctx = {k: v for k, v in (err.get("ctx") or {}).items() if isinstance(v, str | int | float | bool)}
    mapping = {
        "missing": "REQUIRED",
        "greater_than": "MUST_BE_GREATER",
        "greater_than_equal": "MUST_BE_GREATER_OR_EQUAL",
        "less_than_equal": "MUST_BE_LESS_OR_EQUAL",
        "string_too_short": "TOO_SHORT",
        "string_too_long": "TOO_LONG",
        "string_pattern_mismatch": "INVALID_FORMAT",
        "enum": "INVALID_VALUE",
        "literal_error": "INVALID_VALUE",
        "uuid_parsing": "INVALID_UUID",
        "extra_forbidden": "UNKNOWN_FIELD",
    }
    return mapping.get(t, t.upper()), ctx


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        extra = dict(exc.extra)
        payload: dict[str, Any] = {"errors": [e.model_dump() for e in exc.errors] if exc.errors else None}
        payload.update(extra)
        resp = _problem(request, exc.status, exc.code, exc.detail, **payload)
        resp.headers.update(exc.headers)
        return resp

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors: list[dict[str, Any]] = []
        for e in exc.errors():
            code, params = _pyd_code(e)
            errors.append({"field": _loc_to_field(tuple(e.get("loc", ()))), "code": code, "params": params})
        n = len(errors)
        return _problem(
            request, 422, "VALIDATION_ERROR", f"Hay {n} error{'es' if n != 1 else ''} en la peticion", errors=errors
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 401: "NOT_AUTHENTICATED"}.get(
            exc.status_code, "BAD_REQUEST"
        )
        return _problem(request, exc.status_code, code, _TITLES.get(exc.status_code, "Error"))

    @app.exception_handler(StaleDataError)
    async def _stale(request: Request, exc: StaleDataError) -> JSONResponse:
        # Otra transaccion modifico o borro la fila entre la lectura y la escritura (bloqueo optimista)
        return _problem(request, 409, "VERSION_CONFLICT", "El registro ha cambiado desde que lo cargaste")

    @app.exception_handler(DBAPIError)
    async def _dbapi(request: Request, exc: DBAPIError) -> JSONResponse:
        state = getattr(exc.orig, "sqlstate", None)
        if state in RETRYABLE_SQLSTATES:  # 40P01 interbloqueo, 40001 fallo de serializacion
            log.warning("concurrent_conflict", sqlstate=state, path=request.url.path)
            resp = _problem(
                request,
                409,
                "CONCURRENT_MODIFICATION",
                "Otra operacion simultanea ha afectado a los mismos datos; reintenta",
            )
            resp.headers["Retry-After"] = "1"
            return resp
        log.error("database_error", exc_info=exc, path=request.url.path, sqlstate=state, level=logging.ERROR)
        return _problem(request, 500, "INTERNAL_ERROR", "Ha ocurrido un error interno")

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled_exception", exc_info=exc, path=request.url.path, level=logging.ERROR)
        return _problem(request, 500, "INTERNAL_ERROR", "Ha ocurrido un error interno")
