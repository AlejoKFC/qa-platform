"""Security review follow-ups: recipients, manual sends, messages, metrics, quotes, sessions."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.evaluator import verify_quotes
from app.ai.schemas import CriterionResult, ModelOutput
from app.api import login_guard
from app.api import reports as reports_api
from app.api.reports import get_email_sender
from app.core.config import Settings, get_settings
from app.core.security import create_access_token
from app.db.models import Campaign, Evaluation, User
from app.main import app
from app.reports.data import build_daily_report, yesterday
from app.reports.service import MAX_MANUAL_SENDS_PER_HOUR, set_recipients
from app.services.review import review_metrics
from tests.helpers import (
    PASSWORD,
    login_headers,
    make_campaign_with_user,
    make_evaluated,
    make_staff,
    staff_headers,
)


def _settings(**overrides: object) -> Settings:
    base = get_settings().model_dump()
    base.update(smtp_host="smtp.test")
    base.update(overrides)
    return Settings(**base)


class FakeSender:
    def __init__(self) -> None:
        self.sent: list[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)


@pytest.fixture
def fake_sender() -> Iterator[FakeSender]:
    sender = FakeSender()
    app.dependency_overrides[get_email_sender] = lambda: sender
    yield sender
    app.dependency_overrides.pop(get_email_sender, None)


# ---------------------------------------------------------------- report recipients


def test_recipients_outside_the_allowed_domains_are_rejected(
    db: Session, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    make_staff(db, "dev.one", "developer")
    monkeypatch.setattr(
        reports_api, "get_settings", lambda: _settings(report_allowed_domains="acme.com")
    )
    headers = staff_headers(client, "dev.one")
    url = f"/staff/campaigns/{campaign.id}/reports/recipients"

    outside = client.put(url, json={"recipients": ["someone@gmail.com"]}, headers=headers)
    assert outside.status_code == 422 and "outside the allowed domains" in outside.json()["detail"]
    lookalike = client.put(url, json={"recipients": ["boss@notacme.com"]}, headers=headers)
    assert lookalike.status_code == 422
    ok = client.put(url, json={"recipients": ["lead@acme.com", "qa@ops.acme.com"]}, headers=headers)
    assert ok.json() == ["lead@acme.com", "qa@ops.acme.com"]

    info = client.get(f"/staff/campaigns/{campaign.id}/reports", headers=headers).json()
    assert info["allowed_domains"] == ["acme.com"]
    assert info["recipients_changed_by"] == "dev.one" and info["recipients_changed_at"]


def test_manual_sends_are_limited_per_hour(
    db: Session, client: TestClient, fake_sender: FakeSender, monkeypatch: pytest.MonkeyPatch
) -> None:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    set_recipients(db, campaign, ["lead@acme.com"])
    make_staff(db, "dev.one", "developer")
    monkeypatch.setattr(reports_api, "get_settings", lambda: _settings())
    headers = staff_headers(client, "dev.one")
    url = f"/staff/campaigns/{campaign.id}/reports/send"
    for _ in range(MAX_MANUAL_SENDS_PER_HOUR):
        assert client.post(url, json={}, headers=headers).status_code == 200
    blocked = client.post(url, json={}, headers=headers)
    assert blocked.status_code == 429 and "Retry-After" in blocked.headers
    assert len(fake_sender.sent) == MAX_MANUAL_SENDS_PER_HOUR


# ---------------------------------------------------------------- English messages


def test_validation_messages_reach_the_ui_in_english(db: Session, client: TestClient) -> None:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    make_staff(db, "dev.one", "developer")
    response = client.post(
        f"/staff/campaigns/{campaign.id}/analysts",
        json={"username": "new.analyst", "password": "short"},
        headers=staff_headers(client, "dev.one"),
    )
    assert response.status_code == 422
    assert "The password must be at least" in response.json()["detail"]


# ---------------------------------------------------------------- one definition of agreement


def test_home_and_daily_report_show_the_same_agreement(db: Session, client: TestClient) -> None:
    campaign, interaction = make_evaluated(db, "acme", "ana.acme", identity=80, closing=60)
    headers = login_headers(client, "ana.acme")
    client.post(
        f"/interactions/{interaction.id}/review",
        json={"action": "correct", "scores": {"verifies_identity": 85, "closing": 20}},
        headers=headers,
    )
    evaluation = db.scalars(select(Evaluation)).one()
    db.refresh(evaluation)
    home = review_metrics(db, db.get(Campaign, campaign.id))  # type: ignore[arg-type]
    day = (
        evaluation.reviewed_at.astimezone(UTC).date()
        if evaluation.reviewed_at
        else yesterday("UTC")
    )
    report = build_daily_report(db, db.get(Campaign, campaign.id), day, "UTC")  # type: ignore[arg-type]
    assert home.concordance == report.agreement_rate == 50.0  # 1 of 2 criteria within 10 points


# ---------------------------------------------------------------- quotes


def test_quotes_too_short_to_point_at_one_place_are_dropped() -> None:
    output = ModelOutput(
        criteria={
            "closing": CriterionResult(
                score=90, evidence="x", quotes=["ok", "Thanks", "Anything else I can help with?"]
            )
        }
    )
    content = "Agent: ok\nAgent: Thanks\nAgent: Anything else I can help with?"
    assert verify_quotes(output, content).criteria["closing"].quotes == [
        "Anything else I can help with?"
    ]


# ---------------------------------------------------------------- sessions


def _claims(token: str) -> dict[str, object]:
    return jwt.decode(token, options={"verify_signature": False})


def test_stay_signed_in_renews_the_token_but_keeps_the_sign_in_time(
    db: Session, client: TestClient
) -> None:
    make_campaign_with_user(db, "acme", "ana.acme")
    headers = login_headers(client, "ana.acme")
    old_token = headers["Authorization"].split()[1]
    response = client.post("/auth/refresh", headers=headers)
    assert response.status_code == 200
    new_token = response.json()["access_token"]
    assert _claims(new_token)["auth_time"] == _claims(old_token)["auth_time"]
    assert client.get("/me", headers={"Authorization": f"Bearer {new_token}"}).status_code == 200


def test_sessions_cannot_be_renewed_forever(
    db: Session, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_campaign_with_user(db, "acme", "ana.acme")
    user = db.scalars(select(User)).one()
    signed_in_long_ago = datetime.now(UTC) - timedelta(hours=13)
    token = create_access_token(user.id, "analyst", auth_time=signed_in_long_ago)
    monkeypatch.setattr(login_guard, "get_settings", lambda: _settings(max_session_hours=12))
    response = client.post("/auth/refresh", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert "maximum length" in response.json()["detail"]


def test_staff_and_analyst_sessions_renew_separately(db: Session, client: TestClient) -> None:
    make_campaign_with_user(db, "acme", "ana.acme")
    make_staff(db, "boss.one", "manager")
    staff = staff_headers(client, "boss.one")
    analyst = login_headers(client, "ana.acme")
    assert client.post("/staff/auth/refresh", headers=staff).status_code == 200
    assert client.post("/staff/auth/refresh", headers=analyst).status_code == 401
    assert client.post("/auth/refresh", headers=staff).status_code == 401
    assert client.post("/auth/refresh").status_code == 401
    assert PASSWORD  # helpers share one demo password
