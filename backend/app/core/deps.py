from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.db.models import StaffUser, User
from app.db.session import get_db

_bearer = HTTPBearer(auto_error=False)
DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: DbSession,
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid session",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        raise unauthorized
    # La campaña se lee de la BD en cada request, no del token:
    # si se reasigna o desactiva a un usuario, el cambio aplica de inmediato.
    user = db.get(User, user_id)
    if user is None or not user.is_active or user.campaign.status != "active":
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_current_staff(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    db: DbSession,
) -> StaffUser:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid session",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    staff_id = decode_access_token(credentials.credentials, kind="staff")
    if staff_id is None:
        raise unauthorized
    staff = db.get(StaffUser, staff_id)
    if staff is None or not staff.is_active:
        raise unauthorized
    return staff


CurrentStaff = Annotated[StaffUser, Depends(get_current_staff)]


def require_role(role: str) -> Callable[[StaffUser], StaffUser]:
    """El rol se lee de la BD en cada request, no del token."""

    def check(staff: CurrentStaff) -> StaffUser:
        if staff.role != role:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"This action requires the {role} role")
        return staff

    return check


Developer = Annotated[StaffUser, Depends(require_role("developer"))]
Manager = Annotated[StaffUser, Depends(require_role("manager"))]


def bearer_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid session")
    return credentials.credentials


BearerToken = Annotated[str, Depends(bearer_token)]
