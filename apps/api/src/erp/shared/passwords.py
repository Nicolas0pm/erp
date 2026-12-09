"""Contrasenas: Argon2id, politica minima y lista local de contrasenas comunes (arquitectura 7.1)."""

from functools import lru_cache
from importlib import resources

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from erp.shared.errors import unprocessable

MIN_LENGTH = 10
_hasher = PasswordHasher()  # Argon2id por defecto
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing")


@lru_cache
def _common() -> frozenset[str]:
    text = resources.files("erp.shared").joinpath("common_passwords.txt").read_text(encoding="utf-8")
    return frozenset(line.strip().lower() for line in text.splitlines() if line.strip())


def hash_password(plain: str) -> str:
    return _hasher.hash(plain)


def verify_password(hashed: str | None, plain: str) -> bool:
    """Verifica en tiempo comparable aunque el usuario no exista (hashed=None)."""
    try:
        _hasher.verify(hashed or _DUMMY_HASH, plain)
    except (VerifyMismatchError, InvalidHashError):
        return False
    except Exception:  # hash corrupto u otros fallos de argon2: se trata como credencial invalida
        return False
    return hashed is not None


def needs_rehash(hashed: str) -> bool:
    try:
        return _hasher.check_needs_rehash(hashed)
    except InvalidHashError:
        return False


def validate_password(plain: str, *, field: str = "new_password", email: str | None = None) -> None:
    """Lanza 422 PASSWORD_TOO_WEAK si no cumple la politica. Nunca registra la contrasena."""
    if len(plain) < MIN_LENGTH:
        raise unprocessable(field, "PASSWORD_TOO_WEAK", "La contrasena es demasiado debil", min_length=MIN_LENGTH)
    low = plain.lower()
    if low in _common() or len(set(low)) < 4:
        raise unprocessable(field, "PASSWORD_TOO_WEAK", "La contrasena es demasiado comun")
    if email and low == email.lower():
        raise unprocessable(field, "PASSWORD_TOO_WEAK", "La contrasena no puede ser el email")
