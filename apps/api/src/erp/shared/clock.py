"""Reloj de la aplicacion (UTC). Centralizado para poder fijarlo en los tests.

`set_clock` fija el reloj de TODO el proceso (tests). `use_clock` lo fija solo en el contexto actual (ContextVar):
lo usa el seed de la empresa demo para fechar documentos en el pasado sin afectar a las peticiones reales que
el mismo proceso atiende a la vez.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

_override: Callable[[], datetime] | None = None
_ctx_override: ContextVar[Callable[[], datetime] | None] = ContextVar("erp_clock_override", default=None)


def utcnow() -> datetime:
    fn = _ctx_override.get() or _override
    return fn() if fn else datetime.now(UTC)


def audit_now() -> datetime:
    """Marca de tiempo de la auditoria: ignora el reloj simulado POR CONTEXTO del seed demo (las filas retrofechadas
    caerian en la particion `audit_log_default`, que debe estar siempre vacia) pero respeta el reloj global de tests."""
    return _override() if _override else datetime.now(UTC)


def set_clock(fn: Callable[[], datetime] | None) -> None:
    global _override
    _override = fn


@contextmanager
def use_clock(fn: Callable[[], datetime]) -> Iterator[None]:
    """Reloj simulado solo para el hilo/contexto que lo usa (y las tareas que hereden su contexto)."""
    token = _ctx_override.set(fn)
    try:
        yield
    finally:
        _ctx_override.reset(token)
