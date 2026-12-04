from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import DUMMY_HASH, verify_password
from app.db.models import User


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        verify_password(password, DUMMY_HASH)  # iguala el tiempo de respuesta
        return None
    if not verify_password(password, user.password_hash) or not user.is_active:
        return None
    if user.campaign.status != "active":
        return None  # la campaña aún no fue aprobada (o fue rechazada)
    return user
