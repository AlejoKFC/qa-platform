"""Altas de campañas y usuarios. Las usan el CLI y los tests (no hay rol admin en la app)."""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.models import CHANNELS, Campaign, User

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,59}$")
MIN_PASSWORD_LENGTH = 8


def get_campaign_by_slug(db: Session, slug: str) -> Campaign | None:
    return db.scalar(select(Campaign).where(Campaign.slug == slug))


def enabled_channels(campaign: Campaign) -> list[str]:
    """Canales que maneja la campaña (define qué pestañas ve el analista)."""
    configured = campaign.settings.get("channels", list(CHANNELS))
    return [c for c in CHANNELS if c in configured] or ["chat"]


def create_campaign(
    db: Session,
    slug: str,
    name: str,
    branding: dict[str, Any] | None = None,
    channels: list[str] | None = None,
) -> Campaign:
    if not _SLUG.match(slug):
        raise ValueError("Invalid slug: use lowercase letters, numbers and hyphens (2-60 chars)")
    if not name.strip():
        raise ValueError("The campaign name cannot be empty")
    if get_campaign_by_slug(db, slug) is not None:
        raise ValueError(f"A campaign with slug '{slug}' already exists")
    chosen = channels or list(CHANNELS)
    if not set(chosen) <= set(CHANNELS):
        raise ValueError(f"Valid channels: {', '.join(CHANNELS)}")
    campaign = Campaign(
        slug=slug, name=name.strip(), branding=branding or {}, settings={"channels": chosen}
    )
    db.add(campaign)
    db.commit()
    return campaign


def create_user(db: Session, username: str, password: str, campaign: Campaign) -> User:
    if not 3 <= len(username) <= 60:
        raise ValueError("The username must be 3 to 60 characters long")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The password must be at least {MIN_PASSWORD_LENGTH} characters long")
    if db.scalar(select(User).where(User.username == username)) is not None:
        raise ValueError(f"The username '{username}' is already taken")
    user = User(
        username=username,
        password_hash=hash_password(password),
        campaign_id=campaign.id,
    )
    db.add(user)
    db.commit()
    return user
