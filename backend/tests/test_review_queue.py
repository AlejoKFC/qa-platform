"""Review queue: priority order, filters and pagination of the interactions list."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Evaluation, Interaction
from tests.helpers import (
    add_evaluated,
    add_interaction,
    login_headers,
    make_campaign_with_user,
    make_rubric,
)

HIGH = [{"type": "critical_criterion_failed", "severity": "high", "evidence": "x"}]
LOW = [{"type": "tone", "severity": "low", "evidence": "y"}]


def _set(db: Session, interaction: Interaction, minutes_ago: int, **fields: object) -> None:
    interaction.occurred_at = datetime.now(UTC) - timedelta(minutes=minutes_ago)
    evaluation = db.scalar(select(Evaluation).where(Evaluation.interaction_id == interaction.id))
    if evaluation is not None:
        for key, value in fields.items():
            setattr(evaluation, key, value)
    db.commit()


@pytest.fixture
def cases(db: Session) -> dict[str, int]:
    """identity 60% + closing 40% = ai_total."""
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    rubric = make_rubric(db, campaign)
    made = {
        "high_alert": add_evaluated(db, campaign, rubric, "Ana", 90, 40),  # 70 + high alert
        "low_score": add_evaluated(db, campaign, rubric, "Ana", 30, 55),  # 40
        "good": add_evaluated(db, campaign, rubric, "Bo", 90, 90),  # 90
        "on_hold": add_evaluated(db, campaign, rubric, "Bo", 50, 50),  # 50
        "reviewed": add_evaluated(db, campaign, rubric, "Bo", 20, 20),  # 20, already approved
        "failed": add_evaluated(db, campaign, rubric, "Ana", 0, 0),  # AI failed: no score
        "not_analyzed": add_interaction(db, campaign, "Agent: hi", "Ana"),
    }
    _set(db, made["high_alert"], 10, alerts=HIGH)
    _set(db, made["low_score"], 20, alerts=LOW)
    _set(db, made["good"], 30)
    _set(db, made["on_hold"], 40, status="on_hold")
    _set(db, made["reviewed"], 50, status="approved", final_total=20.0)
    _set(
        db,
        made["failed"],
        5,
        ai_total=None,
        ai_scores={},
        alerts=[{"type": "evaluation_failed", "severity": "high", "evidence": "invalid output"}],
    )
    _set(db, made["not_analyzed"], 1)
    return {name: interaction.id for name, interaction in made.items()}


def _ids(client: TestClient, **params: str | int) -> tuple[list[int], int]:
    headers = login_headers(client, "ana.acme")
    body = client.get("/interactions", params=params, headers=headers).json()
    return [item["id"] for item in body["items"]], body["total"]


def test_queue_puts_high_alerts_first_then_lowest_score(
    client: TestClient, cases: dict[str, int]
) -> None:
    ids, total = _ids(client, view="queue")
    expected = ["failed", "high_alert", "low_score", "on_hold", "good"]
    assert ids == [cases[name] for name in expected]
    assert total == 5  # reviewed and not-analyzed cases are not in the queue


def test_history_is_newest_first_and_includes_everything(
    client: TestClient, cases: dict[str, int]
) -> None:
    ids, total = _ids(client)
    assert total == 7
    assert ids[0] == cases["not_analyzed"] and ids[-1] == cases["reviewed"]


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"status": "reviewed"}, ["reviewed"]),
        ({"status": "on_hold"}, ["on_hold"]),
        ({"status": "not_analyzed"}, ["not_analyzed"]),
        ({"alerts": "high"}, ["failed", "high_alert"]),
        ({"alerts": "any"}, ["failed", "high_alert", "low_score"]),
        ({"score_below": 60}, ["low_score", "on_hold", "reviewed"]),
    ],
)
def test_filters(
    client: TestClient, cases: dict[str, int], params: dict[str, str | int], expected: list[str]
) -> None:
    ids, total = _ids(client, **params)
    assert sorted(ids) == sorted(cases[name] for name in expected)
    assert total == len(expected)


def test_pagination_walks_every_case_once(client: TestClient, cases: dict[str, int]) -> None:
    first, total = _ids(client, view="queue", limit=2, offset=0)
    second, _ = _ids(client, view="queue", limit=2, offset=2)
    third, _ = _ids(client, view="queue", limit=2, offset=4)
    assert len(first) == len(second) == 2 and len(third) == 1
    assert len(set(first + second + third)) == total == 5


def test_queue_never_shows_other_campaigns(
    db: Session, client: TestClient, cases: dict[str, int]
) -> None:
    other = make_campaign_with_user(db, "other", "otto")
    rubric = make_rubric(db, other)
    add_evaluated(db, other, rubric, "Otto", 0, 0)
    ids, total = _ids(client, view="queue")
    assert total == 5
    assert set(ids) <= set(cases.values())


def test_invalid_filters_are_rejected(client: TestClient, cases: dict[str, int]) -> None:
    headers = login_headers(client, "ana.acme")
    for params in ({"view": "urgent"}, {"status": "done"}, {"score_below": 0}):
        assert client.get("/interactions", params=params, headers=headers).status_code == 422
