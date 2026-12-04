"""Nightly evaluation job: when it runs, how much it does and how it fails."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.providers.base import ProviderError
from app.ai.providers.mock import MockProvider
from app.core.config import Settings, get_settings
from app.db.models import Campaign, Evaluation, JobRun
from app.jobs.nightly import MAX_ATTEMPTS_PER_DAY, evaluate_campaign, run_nightly_evaluation
from app.services import evaluation as evaluation_service
from tests.helpers import add_interaction, make_campaign_with_user, make_rubric

DAY = date(2026, 12, 2)


def _settings(**overrides: object) -> Settings:
    base = get_settings().model_dump()
    base.update(report_timezone="America/Bogota", evaluation_time="02:00")
    base.update(overrides)
    return Settings(**base)


def _bogota(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC) + timedelta(hours=5)


def _campaign_with_pending(db: Session, slug: str, count: int) -> Campaign:
    campaign = make_campaign_with_user(db, slug, f"ana.{slug}")
    make_rubric(db, campaign)
    for n in range(count):
        add_interaction(db, campaign, f"Agent: Let me verify your account {n}.\nAgent: bye")
    return campaign


def _evaluated(db: Session, campaign: Campaign) -> int:
    return len(db.scalars(select(Evaluation).where(Evaluation.campaign_id == campaign.id)).all())


class FailingProvider:
    name = "failing"

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, system: str, user: str, max_tokens: int = 1024) -> str:
        self.calls += 1
        raise ProviderError("rate limited")


def test_does_nothing_before_its_time(db: Session) -> None:
    campaign = _campaign_with_pending(db, "acme", 2)
    assert run_nightly_evaluation(db, MockProvider, _settings(), _bogota(DAY, 1, 59)) is None
    assert _evaluated(db, campaign) == 0


def test_runs_once_per_day_for_active_campaigns_only(db: Session) -> None:
    active = _campaign_with_pending(db, "acme", 3)
    draft = _campaign_with_pending(db, "draft", 2)
    draft.status = "draft"
    db.commit()

    run = run_nightly_evaluation(db, MockProvider, _settings(), _bogota(DAY, 2, 0))
    assert run is not None and run.status == "ok" and run.run_date == DAY
    assert run.summary["campaigns"]["acme"]["evaluated"] == 3
    assert "draft" not in run.summary["campaigns"]
    assert _evaluated(db, active) == 3 and _evaluated(db, draft) == 0

    add_interaction(db, active, "Agent: new one")
    assert run_nightly_evaluation(db, MockProvider, _settings(), _bogota(DAY, 2, 1)) is None
    tomorrow = run_nightly_evaluation(
        db, MockProvider, _settings(), _bogota(DAY, 23, 0) + timedelta(hours=4)
    )
    assert tomorrow is not None and tomorrow.summary["campaigns"]["acme"]["evaluated"] == 1


def test_works_through_the_backlog_in_batches_up_to_the_nightly_limit(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign = _campaign_with_pending(db, "acme", 7)
    small_batches = _settings(ai_max_evals_per_run=3, nightly_eval_limit=5)
    monkeypatch.setattr(evaluation_service, "get_settings", lambda: small_batches)
    totals = evaluate_campaign(db, campaign, MockProvider(), small_batches)
    assert totals.evaluated == 5  # 3 + 2, then the nightly limit stops it
    assert _evaluated(db, campaign) == 5


def test_stops_when_the_provider_is_failing(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    campaign = _campaign_with_pending(db, "acme", 6)
    small_batches = _settings(ai_max_evals_per_run=2, nightly_eval_limit=100)
    monkeypatch.setattr(evaluation_service, "get_settings", lambda: small_batches)
    provider = FailingProvider()
    totals = evaluate_campaign(db, campaign, provider, small_batches)
    assert totals.postponed == 2  # one batch, then it stops instead of hammering the API
    assert provider.calls == 2
    assert _evaluated(db, campaign) == 0


def test_a_broken_configuration_is_recorded_and_retried_at_most_three_times(db: Session) -> None:
    _campaign_with_pending(db, "acme", 1)

    def broken() -> MockProvider:
        raise ValueError("AI_PROVIDER=anthropic requires ANTHROPIC_API_KEY")

    for minute in range(MAX_ATTEMPTS_PER_DAY):
        run = run_nightly_evaluation(db, broken, _settings(), _bogota(DAY, 2, minute))
        assert run is not None and run.status == "failed"
        assert "ANTHROPIC_API_KEY" in run.summary["error"]
    assert run_nightly_evaluation(db, broken, _settings(), _bogota(DAY, 3, 0)) is None
    assert len(db.scalars(select(JobRun)).all()) == MAX_ATTEMPTS_PER_DAY
