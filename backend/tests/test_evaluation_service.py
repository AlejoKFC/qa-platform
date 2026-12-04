from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.providers.mock import MockProvider
from app.db.models import Evaluation, Rubric
from app.services.evaluation import evaluate_pending
from tests.helpers import add_interaction, login_headers, make_campaign_with_user

RUBRIC = [
    {"id": "verifies_identity", "weight": 60, "critical": True, "description": "Verifies customer"},
    {"id": "closing", "weight": 40, "critical": False, "description": "Closes politely"},
]


def _setup(db: Session, slug: str, username: str, content: str):  # type: ignore[no-untyped-def]
    campaign = make_campaign_with_user(db, slug, username)
    db.add(Rubric(campaign_id=campaign.id, version=1, criteria=RUBRIC, status="active"))
    db.commit()
    add_interaction(db, campaign, content)
    return campaign


def _count(db: Session, campaign_id: int) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Evaluation)
            .where(Evaluation.campaign_id == campaign_id)
        )
        or 0
    )


def test_evaluates_only_the_requested_campaign(db: Session) -> None:
    a = _setup(db, "cliente-a", "ana", "Agent: I will verify you.\nAgent: Anything else?")
    b = _setup(db, "cliente-b", "beto", "Agent: ok.")

    summary = evaluate_pending(db, a, MockProvider(), limit=10)

    assert summary.evaluated == 1
    assert _count(db, a.id) == 1
    assert _count(db, b.id) == 0


def test_second_run_does_not_reevaluate(db: Session) -> None:
    a = _setup(db, "cliente-a", "ana", "Agent: I will verify you.")
    evaluate_pending(db, a, MockProvider(), limit=10)
    second = evaluate_pending(db, a, MockProvider(), limit=10)
    assert second.evaluated == 0
    assert _count(db, a.id) == 1


def test_campaign_without_active_rubric_is_skipped(db: Session) -> None:
    campaign = make_campaign_with_user(db, "cliente-a", "ana")
    add_interaction(db, campaign, "Agent: hi")
    summary = evaluate_pending(db, campaign, MockProvider(), limit=10)
    assert summary.evaluated == 0
    assert "rúbrica" in summary.note


def test_limit_caps_the_number_of_evaluations(db: Session) -> None:
    a = _setup(db, "cliente-a", "ana", "Agent: one")
    add_interaction(db, a, "Agent: two")
    add_interaction(db, a, "Agent: three")
    assert evaluate_pending(db, a, MockProvider(), limit=2).evaluated == 2


def test_api_shows_evaluation_only_to_the_owning_campaign(client: TestClient, db: Session) -> None:
    a = _setup(db, "cliente-a", "ana", "Agent: I will verify you.\nAgent: Anything else?")
    b = _setup(db, "cliente-b", "beto", "Agent: ok.")
    evaluate_pending(db, a, MockProvider(), limit=10)
    evaluate_pending(db, b, MockProvider(), limit=10)

    headers = login_headers(client, "ana")
    rows = client.get("/interactions", headers=headers).json()["items"]

    assert len(rows) == 1
    assert rows[0]["evaluated"] is True
    assert rows[0]["ai_total"] is not None
    detail = client.get(f"/interactions/{rows[0]['id']}", headers=headers).json()
    assert detail["evaluation"]["rubric_version"] == 1
    assert {c["id"] for c in detail["evaluation"]["criteria"]} == {"verifies_identity", "closing"}
