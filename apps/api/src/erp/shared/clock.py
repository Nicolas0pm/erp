"""Reloj de la aplicacion (UTC). Centralizado para poder fijarlo en los tests."""

from collections.abc import Callable
from datetime import UTC, datetime

_override: Callable[[], datetime] | None = None


def utcnow() -> datetime:
    return _override() if _override else datetime.now(UTC)


def set_clock(fn: Callable[[], datetime] | None) -> None:
    global _override
    _override = fn
