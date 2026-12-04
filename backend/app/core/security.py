import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

_hasher = PasswordHasher()
# Hash de relleno: se verifica cuando el usuario no existe, para que el login
# tarde parecido exista o no el usuario (evita enumerar usuarios por tiempo).
DUMMY_HASH = _hasher.hash("relleno-para-igualar-tiempos")


HASH_SLOT_WAIT_SECONDS = 5


class HashingBusy(Exception):
    """Every password-hashing slot stayed busy: the server is under a login flood."""


@lru_cache
def _hash_slots() -> threading.BoundedSemaphore:
    return threading.BoundedSemaphore(get_settings().password_hash_concurrency)


@contextmanager
def _hash_slot() -> Iterator[None]:
    """Caps memory: each argon2 run takes ~64 MB, so only N run at the same time."""
    slots = _hash_slots()
    if not slots.acquire(timeout=HASH_SLOT_WAIT_SECONDS):
        raise HashingBusy()
    try:
        yield
    finally:
        slots.release()


def hash_password(password: str) -> str:
    with _hash_slot():
        return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    with _hash_slot():
        try:
            return _hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False


def create_access_token(
    subject_id: int, kind: str = "analyst", auth_time: datetime | None = None
) -> str:
    """`kind` separa los mundos: un token de analista no sirve en el portal de staff ni al revés.

    `auth_time` is when the person typed their password. Refreshing keeps it, so a session can
    be extended while in use but never beyond MAX_SESSION_HOURS from the real sign-in.
    """
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(subject_id),
        "kind": kind,
        "iat": now,
        "auth_time": int((auth_time or now).timestamp()),
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def token_auth_time(token: str) -> datetime | None:
    """Sign-in time of a VALID token (older tokens without the claim: their issue time)."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        return datetime.fromtimestamp(int(payload.get("auth_time", payload["iat"])), UTC)
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def decode_access_token(token: str, kind: str = "analyst") -> int | None:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        if payload.get("kind") != kind:
            return None
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
