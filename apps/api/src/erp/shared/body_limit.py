"""Limite de tamano del cuerpo (S4): corta con 413 antes de autenticar y sin confiar en Content-Length.

- Content-Length declarado por encima del limite -> 413 inmediato.
- Sin Content-Length (chunked) o mintiendo: se cuentan los bytes recibidos y se corta al pasar el limite.
- Limite: `max_upload_mb` para multipart/form-data (subidas) y 1 MB para el resto.
"""

from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from erp.config import get_settings
from erp.shared.errors import AppError, _problem

_DETAIL = "El cuerpo de la peticion supera el tamano maximo"
JSON_LIMIT = 1024 * 1024
MULTIPART_OVERHEAD = 64 * 1024  # cabeceras y delimitadores de las partes


def limit_for(content_type: str) -> int:
    if content_type.lower().startswith("multipart/form-data"):
        return get_settings().max_upload_mb * 1024 * 1024 + MULTIPART_OVERHEAD
    return JSON_LIMIT


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        limit = limit_for(headers.get("content-type", ""))
        declared = headers.get("content-length")
        if declared is not None:
            try:
                too_big = int(declared) > limit
            except ValueError:
                too_big = False  # el servidor HTTP ya rechaza longitudes mal formadas
            if too_big:
                await _problem(Request(scope), 413, "PAYLOAD_TOO_LARGE", _DETAIL)(scope, receive, send)
                return

        received = 0
        exceeded = False
        started = False

        async def counting_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    # FastAPI convierte los errores al leer el cuerpo en 400; la respuesta se sustituye abajo.
                    raise AppError(413, "PAYLOAD_TOO_LARGE", _DETAIL)
            return message

        async def reject() -> None:
            await _problem(Request(scope), 413, "PAYLOAD_TOO_LARGE", _DETAIL)(scope, receive, send)

        async def guarded_send(message: Message) -> None:
            nonlocal started
            if exceeded:
                if not started and message["type"] == "http.response.start":
                    started = True
                    await reject()
                return  # se descarta lo que intentara enviar la app
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except Exception:
            if exceeded and not started:
                await reject()
                return
            raise
