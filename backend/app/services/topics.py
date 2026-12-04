"""Recurring topics: what customers contact about, how often, and how well it goes."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import Integer, and_, case, func
from sqlalchemy.orm import Session

from app.core.scope import scoped_select
from app.db.models import Evaluation, Interaction
from app.services.evaluation import active_rubric


@dataclass
class TopicStat:
    topic: str
    count: int
    share: float  # % of the classified interactions in the period
    average_score: float | None
    high_alerts: int
    previous_count: int  # same-length period right before, to show the trend


def _counts(
    db: Session, campaign_id: int, rubric_id: int, start: datetime, end: datetime
) -> dict[str, tuple[int, float | None, int]]:
    high = Evaluation.alerts.contains([{"severity": "high"}])
    rows = db.execute(
        scoped_select(Evaluation, campaign_id)  # the single campaign-isolation choke point
        .with_only_columns(
            Evaluation.topic,
            func.count(),
            func.avg(func.coalesce(Evaluation.final_total, Evaluation.ai_total)),
            func.sum(case((high, 1), else_=0).cast(Integer)),
        )
        .join(
            Interaction,
            and_(
                Interaction.id == Evaluation.interaction_id,
                Interaction.campaign_id == Evaluation.campaign_id,
            ),
        )
        .where(
            Evaluation.rubric_id == rubric_id,
            Evaluation.topic.is_not(None),
            Interaction.occurred_at >= start,
            Interaction.occurred_at < end,
        )
        .group_by(Evaluation.topic)
    ).all()
    return {
        topic: (count, round(float(avg), 1) if avg is not None else None, int(high_alerts or 0))
        for topic, count, avg, high_alerts in rows
    }


def topic_stats(
    db: Session, campaign_id: int, days: int, now: datetime | None = None
) -> list[TopicStat]:
    rubric = active_rubric(db, campaign_id)
    if rubric is None:
        return []
    end = now or datetime.now(UTC)
    start = end - timedelta(days=days)
    current = _counts(db, campaign_id, rubric.id, start, end)
    previous = _counts(db, campaign_id, rubric.id, start - timedelta(days=days), start)
    total = sum(count for count, _, _ in current.values())
    stats = [
        TopicStat(
            topic=topic,
            count=count,
            share=round(100 * count / total, 1) if total else 0.0,
            average_score=average,
            high_alerts=high_alerts,
            previous_count=previous.get(topic, (0, None, 0))[0],
        )
        for topic, (count, average, high_alerts) in current.items()
    ]
    return sorted(stats, key=lambda s: (-s.count, s.topic))
