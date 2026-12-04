"""Shared sign-in flow for analysts and staff: throttle first, then check the password."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.core.security import HashingBusy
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
