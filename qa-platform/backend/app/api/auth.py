from fastapi import APIRouter, HTTPException, status

from app.core.deps import DbSession
from app.core.security import create_access_token
from app.schemas.auth import LoginRequest, TokenResponse
from app.services.auth import authenticate

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: DbSession) -> TokenResponse:
    user = authenticate(db, body.username, body.password)
    if user is None:
        # Mismo mensaje para "no existe" y "clave incorrecta": no revela qué usuarios existen.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o contraseña incorrectos")
    return TokenResponse(access_token=create_access_token(user.id))
