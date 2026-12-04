"""Nightly evaluation: the AI analyzes every active campaign's pending interactions once a day.

It runs before the daily report (EVALUATION_TIME, default 02:00), so the report already includes
the night's analyses. Safe to call every minute: it does nothing before its time or after a
successful run that day, and it gives up for the day after 3 failed attempts.
"""

import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.providers.base import LLMProvider
from app.core.config import Settings
from app.db.models import Campaign, JobRun
from app.jobs.schedule import is_due, local_today
from app.services.evaluation import evaluate_pending

JOB_NAME = "nightly_evaluation"
MAX_ATTEMPTS_PER_DAY = 3
log = logging.getLogger("scheduler")


@dataclass
class CampaignTotals:
    evaluated: int = 0
    marked_for_human: int = 0
    postponed: int = 0
    note: str = ""

    @property
    def processed(self) -> int:
        return self.evaluated + self.marked_for_human


def evaluate_campaign(
    db: Session, campaign: Campaign, provider: LLMProvider, settings: Settings
) -> CampaignTotals:
    """Evaluates in batches (each capped by AI_MAX_EVALS_PER_RUN) up to NIGHTLY_EVAL_LIMIT."""
    totals = CampaignTotals()
    while totals.processed < settings.nightly_eval_limit:
        batch = evaluate_pending(
            db, campaign, provider, limit=settings.nightly_eval_limit - totals.processed
        )
        totals.evaluated += batch.evaluated
        totals.marked_for_human += batch.marked_for_human
        totals.postponed += batch.postponed
        totals.note = batch.note
        if batch.postponed:  # the provider is struggling: stop instead of hammering it
            break
        if batch.evaluated + batch.marked_for_human == 0:  # nothing left
            break
    return totals


def run_nightly_evaluation(
    db: Session,
    provider_factory: Callable[[], LLMProvider],
    settings: Settings,
    now: datetime | None = None,
) -> JobRun | None:
    """Runs the job if it is due and has not succeeded today. Returns the run or None."""
    now = now or datetime.now(UTC)
    if not is_due(settings.report_timezone, settings.evaluation_time, now):
        return None
    run_date = local_today(settings.report_timezone, now)
    runs = list(
        db.scalars(select(JobRun).where(JobRun.job == JOB_NAME, JobRun.run_date == run_date))
    )
    if any(r.status == "ok" for r in runs) or len(runs) >= MAX_ATTEMPTS_PER_DAY:
        return None

    run = JobRun(job=JOB_NAME, run_date=run_date, status="ok", summary={}, started_at=now)
    try:
        provider = provider_factory()
        campaigns = db.scalars(
            select(Campaign).where(Campaign.status == "active").order_by(Campaign.id)
        ).all()
        summary: dict[str, Any] = {"provider": provider.name, "campaigns": {}}
        for campaign in campaigns:
            totals = evaluate_campaign(db, campaign, provider, settings)
            summary["campaigns"][campaign.slug] = asdict(totals)
        run.summary = summary
    except Exception as error:  # a broken config or provider must not kill the scheduler
        db.rollback()
        log.exception("Nightly evaluation failed")
        run.status = "failed"
        run.summary = {"error": f"{type(error).__name__}: {error}"[:500]}
    db.add(run)
    try:
        db.commit()
    except IntegrityError:  # another scheduler process recorded today's run first
        db.rollback()
        return None
    return run
