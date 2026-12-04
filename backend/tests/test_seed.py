from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Campaign, Interaction
from app.seed import seed_demo


def test_seed_creates_two_campaigns_and_is_idempotent(db: Session) -> None:
    first_run = seed_demo(db)
    assert first_run
    assert db.scalar(select(func.count()).select_from(Campaign)) == 3  # 2 activas + 1 pendiente
    interactions_before = db.scalar(select(func.count()).select_from(Interaction))

    second_run = seed_demo(db)

    assert second_run == []
    assert db.scalar(select(func.count()).select_from(Interaction)) == interactions_before
