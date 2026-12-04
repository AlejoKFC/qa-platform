from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.ai.topics import campaign_topics
from app.core.deps import CurrentUser, DbSession
from app.db.models import Campaign
from app.services.topics import topic_stats

router = APIRouter(prefix="/topics", tags=["topics"])


class TopicStatOut(BaseModel):
    topic: str
    count: int
    share: float
    average_score: float | None
    high_alerts: int
    previous_count: int


class TopicsOut(BaseModel):
    days: int
    topics: list[TopicStatOut]
    available: list[str]  # the campaign's closed list (for the filter menu)


@router.get("", response_model=TopicsOut)
def recurring_topics(
    user: CurrentUser, db: DbSession, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> TopicsOut:
    campaign = db.get(Campaign, user.campaign_id)
    available = campaign_topics(campaign.settings if campaign else {})
    stats = topic_stats(db, user.campaign_id, days)
    return TopicsOut(
        days=days,
        topics=[TopicStatOut(**vars(s)) for s in stats],
        available=available,
    )
