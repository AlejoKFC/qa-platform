from fastapi import APIRouter, Request

from app.api.login_guard import ThrottleDep, guarded_login, refreshed_token
from app.core.deps import BearerToken, CurrentUser, DbSession
from app.core.security import create_access_token
from app.schemas.auth import LoginRequest, TokenResponse
from app.services.auth import authenticate

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(
    body: LoginRequest, request: Request, db: DbSession, throttle: ThrottleDep
) -> TokenResponse:
    user = guarded_login(
        throttle,
        request,
        "analyst",
        body.username,
        lambda: authenticate(db, body.username, body.password),
    )
    return TokenResponse(access_token=create_access_token(user.id))


@router.post("/refresh", response_model=TokenResponse)
def refresh(user: CurrentUser, token: BearerToken) -> TokenResponse:
    """ "Stay signed in": a new token while the current one is still valid."""
    return TokenResponse(access_token=refreshed_token(token, user.id, "analyst"))
