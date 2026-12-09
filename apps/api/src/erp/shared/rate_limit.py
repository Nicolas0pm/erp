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


def client_ip(request: Request) -> str:
    """IP del cliente; X-Forwarded-For solo si la conexion viene de un proxy de confianza."""
    peer = request.client.host if request.client else "unknown"
    trusted = get_settings().trusted_proxies
    xff = request.headers.get("x-forwarded-for")
    if xff and peer in trusted:
        # el ultimo valor lo anade el proxy de confianza
        return xff.split(",")[-1].strip() or peer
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
