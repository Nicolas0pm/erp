"""Middleware ASGI puro: X-Request-ID, cabeceras de seguridad, Cache-Control y registro de peticiones."""

import re
import time
from contextvars import ContextVar
from typing import Any

import structlog
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from erp.shared.ids import uuid7

log = structlog.get_logger()
quiet_requests: ContextVar[bool] = ContextVar("erp_quiet_requests", default=False)
_RID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
SLOW_MS = 2000

SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "strict-origin-when-cross-origin",
    "x-frame-options": "DENY",
    "content-security-policy": "frame-ancestors 'none'",
    "strict-transport-security": "max-age=31536000; includeSubDomains",
}


class RequestMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
        rid = headers.get("x-request-id", "")
        if not _RID.match(rid):
            rid = str(uuid7())
        scope.setdefault("state", {})["request_id"] = rid
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=rid)
        start = time.perf_counter()
        status_holder: dict[str, int] = {"status": 500}
        path = scope["path"]

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status_holder["status"] = message["status"]
                h = MutableHeaders(scope=message)
                h["X-Request-ID"] = rid
                for k, v in SECURITY_HEADERS.items():
                    h.setdefault(k, v)
                if path.startswith("/api"):
                    h["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            ms = round((time.perf_counter() - start) * 1000, 1)
            state: Any = scope.get("state", {})
            fields = {
                "method": scope["method"],
                "path": path,
                "status": status_holder["status"],
                "duration_ms": ms,
                "user_id": state.get("user_id"),
                "company_id": state.get("company_id"),
            }
            if not quiet_requests.get():  # el seed de la demo (hilo propio) no inunda los logs con ~1500 peticiones
                (log.warning if ms > SLOW_MS else log.info)("request", slow=ms > SLOW_MS, **fields)
