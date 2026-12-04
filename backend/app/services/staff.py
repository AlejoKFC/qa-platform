from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import DUMMY_HASH, hash_password, verify_password
from app.db.models import STAFF_ROLES, StaffUser


def create_staff(
    db: Session, username: str, password: str, role: str, display_name: str
) -> StaffUser:
    if role not in STAFF_ROLES:
        raise ValueError(f"role must be one of: {', '.join(STAFF_ROLES)}")
    if not 3 <= len(username) <= 60:
        raise ValueError("username must be 3-60 characters")
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    if db.scalar(select(StaffUser).where(StaffUser.username == username)) is not None:
        raise ValueError(f"staff user '{username}' already exists")
    staff = StaffUser(
        username=username,
        password_hash=hash_password(password),
        role=role,
        display_name=display_name.strip() or username,
    )
    db.add(staff)
    db.commit()
    return staff


def authenticate_staff(db: Session, username: str, password: str) -> StaffUser | None:
    staff = db.scalar(select(StaffUser).where(StaffUser.username == username))
    if staff is None:
        verify_password(password, DUMMY_HASH)  # iguala el tiempo de respuesta
        return None
    if not verify_password(password, staff.password_hash) or not staff.is_active:
        return None
    return staff
