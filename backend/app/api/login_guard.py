"""Shared sign-in flow for analysts and staff: throttle first, then check the password."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.core.config import get_settings
from app.core.security import HashingBusy, create_access_token, token_auth_time
from app.core.throttle import LoginThrottle, TooManyAttempts, get_login_throttle

ThrottleDep = Annotated[LoginThrottle, Depends(get_login_throttle)]


def client_ip(request: Request) -> str:
    # Behind a proxy every request shares the proxy's address. X-Forwarded-For is NOT trusted
    # here on purpose (anyone can send it); production would read it only from a known gateway.
    return request.client.host if request.client else "unknown"


def guarded_login[T](
    throttle: LoginThrottle,
    request: Request,
    kind: str,
    username: str,
    authenticate: Callable[[], T | None],
) -> T:
    """Runs `authenticate` only if this username and IP are not locked; counts failures."""
    ip = client_ip(request)
    try:
        throttle.check(kind, username, ip)
        account = authenticate()
    except TooManyAttempts as error:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many failed sign-in attempts. Try again later.",
            headers={"Retry-After": str(error.retry_after)},
        ) from error
    except HashingBusy as error:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "The server is busy. Try again in a few seconds.",
            headers={"Retry-After": "5"},
        ) from error
    if account is None:
        throttle.record_failure(kind, username, ip)
        # Same message for "unknown user" and "wrong password": it does not reveal real usernames.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect username or password")
    throttle.record_success(kind, username)
    return account


def refreshed_token(token: str, subject_id: int, kind: str) -> str:
    """New token for a still-valid session, keeping the original sign-in time."""
    auth_time = token_auth_time(token)
    limit = timedelta(hours=get_settings().max_session_hours)
    if auth_time is None or datetime.now(UTC) - auth_time > limit:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Your session reached its maximum length. Sign in again.",
        )
    return create_access_token(subject_id, kind, auth_time=auth_time)
