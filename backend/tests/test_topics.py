"""Recurring topics: closed lists, classification, statistics and staff settings."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.evaluator import evaluate
from app.ai.providers.mock import MockProvider
from app.ai.schemas import Criterion
from app.ai.topics import DEFAULT_TOPICS, OTHER, campaign_topics, clean_topics, normalize_topic
from app.db.models import Campaign, Evaluation, Interaction, Rubric
from app.services.evaluation import evaluate_pending, import_evaluations
from tests.helpers import (
    add_interaction,
    login_headers,
    make_campaign_with_user,
    make_rubric,
    make_staff,
    staff_headers,
)

CRITERIA = [
    Criterion(id="verifies_identity", weight=60, critical=True, description="Verifies customer"),
    Criterion(id="closing", weight=40, critical=False, description="Closes politely"),
]
TOPICS = campaign_topics({})


class Scripted:
    name = "scripted"

    def __init__(self, topic: str | None) -> None:
        self.topic = topic
        self.prompt = ""

    def complete(self, system: str, user: str, max_tokens: int = 1024) -> str:
        self.prompt = user
        reply: dict[str, object] = {
            "criteria": {
                "verifies_identity": {"score": 90, "evidence": "x"},
                "closing": {"score": 90, "evidence": "y"},
            },
            "alerts": [],
        }
        if self.topic is not None:
            reply["topic"] = self.topic
        return json.dumps(reply)


# ---------------------------------------------------------------- closed list


def test_topics_always_end_with_other_and_campaigns_can_override() -> None:
    assert campaign_topics({}) == [*DEFAULT_TOPICS, OTHER]
    assert campaign_topics({"topics": ["Cards", "Fees", "other"]}) == ["Cards", "Fees", OTHER]


def test_model_answers_are_mapped_onto_the_list() -> None:
    assert normalize_topic("returns AND refunds", TOPICS) == "Returns and refunds"
    assert normalize_topic("Shipping drama", TOPICS) == OTHER
    assert normalize_topic(None, TOPICS) is None


def test_staff_lists_are_cleaned_and_validated() -> None:
    assert clean_topics([" Card  issues ", "card issues", "Other", "Fees"]) == [
        "Card issues",
        "Fees",
    ]
    for bad in (["Only one"], [f"T{n}" for n in range(21)], ["x" * 61, "Fees"]):
        with pytest.raises(ValueError):
            clean_topics(bad)


def test_evaluation_sends_the_list_and_keeps_a_valid_topic() -> None:
    provider = Scripted("order STATUS")
    result = evaluate(provider, CRITERIA, "chat", "Agent: hi", 6000, topics=TOPICS)
    assert result.topic == "Order status"
    assert "<topics>" in provider.prompt and "Returns and refunds" in provider.prompt
    assert (
        evaluate(Scripted("Weather"), CRITERIA, "chat", "Agent: hi", 6000, topics=TOPICS).topic
        == OTHER
    )
    assert evaluate(Scripted(None), CRITERIA, "chat", "Agent: hi", 6000).topic is None


# ---------------------------------------------------------------- storage


def test_nightly_evaluation_stores_the_topic_with_the_campaign_list(db: Session) -> None:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    campaign.settings = {**campaign.settings, "topics": ["Card issues", "Fees"]}
    db.commit()
    make_rubric(db, campaign)
    add_interaction(db, campaign, "Customer: My card is blocked.\nAgent: Let me verify you.")
    add_interaction(db, campaign, "Customer: Hello?\nAgent: Hi!")
    evaluate_pending(db, campaign, MockProvider(), limit=10)
    topics = sorted(e.topic or "" for e in db.scalars(select(Evaluation)))
    assert topics == ["Card issues", OTHER]


def test_imported_evaluations_keep_their_topic(db: Session) -> None:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    make_rubric(db, campaign)
    interaction = add_interaction(db, campaign, "Agent: hello")
    interaction.external_id = "ext-1"
    db.commit()
    entry = {
        "external_id": "ext-1",
        "criteria": {
            "verifies_identity": {"score": 80, "evidence": "x"},
            "closing": {"score": 80, "evidence": "y"},
        },
        "topic": "account access",
    }
    summary = import_evaluations(
        db, campaign, {"rubric_version": 1, "evaluations": [entry]}, "claude-chat"
    )
    assert summary.imported == 1, summary.errors
    assert db.scalars(select(Evaluation)).one().topic == "Account access"


# ---------------------------------------------------------------- statistics and filters


def _evaluated(
    db: Session,
    campaign: Campaign,
    rubric: Rubric,
    topic: str,
    score: float,
    days_ago: int,
    high: bool = False,
) -> Interaction:
    interaction = add_interaction(db, campaign, "Agent: hi")
    interaction.occurred_at = datetime.now(UTC) - timedelta(days=days_ago)
    db.add(
        Evaluation(
            campaign_id=campaign.id,
            interaction_id=interaction.id,
            rubric_id=rubric.id,
            ai_scores={},
            ai_total=score,
            alerts=[{"type": "rude", "severity": "high", "evidence": "x"}] if high else [],
            status="pending",
            topic=topic,
        )
    )
    db.commit()
    return interaction


def test_topic_statistics_with_trend_and_isolation(db: Session, client: TestClient) -> None:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    rubric = make_rubric(db, campaign)
    _evaluated(db, campaign, rubric, "Order status", 80, 1)
    _evaluated(db, campaign, rubric, "Order status", 60, 2, high=True)
    _evaluated(db, campaign, rubric, "Returns and refunds", 90, 3)
    _evaluated(db, campaign, rubric, "Order status", 50, 40)  # previous period
    other = make_campaign_with_user(db, "other", "otto")
    _evaluated(db, other, make_rubric(db, other), "Order status", 10, 1)

    body = client.get(
        "/topics", params={"days": 30}, headers=login_headers(client, "ana.acme")
    ).json()
    first = body["topics"][0]
    assert first == {
        "topic": "Order status",
        "count": 2,
        "share": 66.7,
        "average_score": 70.0,
        "high_alerts": 1,
        "previous_count": 1,
    }
    assert [t["topic"] for t in body["topics"]] == ["Order status", "Returns and refunds"]
    assert body["available"][-1] == OTHER


def test_list_can_filter_by_topic(db: Session, client: TestClient) -> None:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    rubric = make_rubric(db, campaign)
    wanted = _evaluated(db, campaign, rubric, "Order status", 80, 1)
    _evaluated(db, campaign, rubric, "Complaint", 40, 1)
    page = client.get(
        "/interactions", params={"topic": "Order status"}, headers=login_headers(client, "ana.acme")
    ).json()
    assert [item["id"] for item in page["items"]] == [wanted.id]
    assert page["items"][0]["topic"] == "Order status"


# ---------------------------------------------------------------- staff settings


def test_staff_can_customize_the_topic_list(db: Session, client: TestClient) -> None:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    make_staff(db, "dev.one", "developer")
    headers = staff_headers(client, "dev.one")
    url = f"/staff/campaigns/{campaign.id}/topics"
    assert client.get(url, headers=headers).json() == {
        "topics": [*DEFAULT_TOPICS, OTHER],
        "custom": False,
    }
    assert client.put(url, json={"topics": ["Only one"]}, headers=headers).status_code == 422
    saved = client.put(url, json={"topics": ["Card issues", "Fees"]}, headers=headers).json()
    assert saved == {"topics": ["Card issues", "Fees", OTHER], "custom": True}
    analyst = login_headers(client, "ana.acme")
    assert client.get(url, headers=analyst).status_code == 401
