"""Limitador en memoria por IP (RNF-SEG-008). Una sola instancia (SA-08): basta un dict protegido."""

import ipaddress
import threading
import time
from collections import defaultdict, deque

from fastapi import Request

from erp.config import get_settings
from erp.shared.errors import AppError


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def hit(self, key: str, limit: int, window: float = 60.0) -> float | None:
        """Registra un intento. Devuelve None si esta permitido o los segundos hasta poder reintentar."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return max(1.0, window - (now - q[0]))
            q.append(now)
            return None


limiter = SlidingWindowLimiter()


def _parse_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def _is_trusted(value: str, trusted: list[str]) -> bool:
    """`value` esta en la lista de proxies de confianza (IPs sueltas o redes CIDR)."""
    ip = _parse_ip(value)
    if ip is None:
        return False
    for entry in trusted:
        try:
            if ip in ipaddress.ip_network(entry.strip(), strict=False):
                return True
        except ValueError:
            continue
    return False


def client_ip(request: Request) -> str:
    """IP del cliente. La app es la unica fuente (uvicorn corre con --no-proxy-headers).

    X-Forwarded-For solo se usa si:
    - `TRUSTED_PROXY_HOPS` = n > 0: la app esta detras de n proxies de confianza (p. ej. Vercel + Render = 2) y
      el cliente es el n-esimo valor contando desde la derecha (lo que anade cada proxy; el resto lo controla
      el atacante), o
    - el par TCP esta en `TRUSTED_PROXIES` (IPs o CIDR): se recorre la cabecera de derecha a izquierda saltando
      proxies de confianza y se toma la primera IP que no lo es.
    """
    peer = request.client.host if request.client else "unknown"
    s = get_settings()
    xff = request.headers.get("x-forwarded-for")
    if not xff:
        return peer
    parts = [p.strip() for p in xff.split(",") if p.strip()]
    if not parts:
        return peer
    if s.trusted_proxy_hops > 0:
        # cada proxy anade la IP de su par: con n proxies el cliente es el n-esimo valor desde la derecha
        idx = len(parts) - s.trusted_proxy_hops
        return parts[max(idx, 0)] if _parse_ip(parts[max(idx, 0)]) else peer
    if s.trusted_proxies and _is_trusted(peer, s.trusted_proxies):
        for part in reversed(parts):
            if not _is_trusted(part, s.trusted_proxies):
                return part if _parse_ip(part) else peer
        return parts[0] if _parse_ip(parts[0]) else peer
    return peer


def valid_ip(value: str | None) -> str | None:
    """Solo IPs validas llegan a columnas `inet` (el cliente de tests o un socket Unix no lo son)."""
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        return None


def rate_limit_auth(request: Request) -> None:
    """Dependencia para /auth/login y /auth/password/forgot (por IP y ruta)."""
    wait = limiter.hit(f"{request.url.path}:{client_ip(request)}", get_settings().rate_limit_per_minute)
    if wait is not None:
        raise AppError(
            429,
            "TOO_MANY_ATTEMPTS",
            "Demasiados intentos; espera un momento",
            headers={"Retry-After": str(int(wait) + 1)},
        )


def rate_limit_demo(request: Request) -> None:
    """Dependencia para POST /auth/demo (por IP). Limite propio: el endpoint es publico y crea una sesion."""
    wait = limiter.hit(f"{request.url.path}:{client_ip(request)}", get_settings().demo_rate_limit_per_minute)
    if wait is not None:
        raise AppError(
            429,
            "TOO_MANY_ATTEMPTS",
            "Demasiados intentos; espera un momento",
            headers={"Retry-After": str(int(wait) + 1)},
        )
