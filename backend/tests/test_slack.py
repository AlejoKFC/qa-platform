"""Slack alerts: configuration, digest messages, privacy, failures and the real HTTP sender."""

import json
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.alerts import slack
from app.api.campaign_settings import get_slack_sender
from app.db.models import Campaign, Evaluation, Rubric, StaffUser
from app.main import app
from tests.helpers import (
    add_interaction,
    login_headers,
    make_campaign_with_user,
    make_rubric,
    make_staff,
    staff_headers,
)

WEBHOOK = "https://hooks.slack.com/services/T000/B000/secretsecret1234"
SECRET_TEXT = "Customer: my card number is 4111 1111 1111 1111"
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


class FakeSlack:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.sent: list[tuple[str, dict[str, Any]]] = []

    def send(self, url: str, payload: dict[str, Any]) -> None:
        if self.fail:
            raise slack.AlertError("Slack rejected the message (404: no_service)")
        self.sent.append((url, payload))


def _staff(db: Session) -> StaffUser:
    make_staff(db, "dev.one", "developer")
    return db.scalars(select(StaffUser)).one()


def _case(
    db: Session, campaign: Campaign, created: datetime, high: bool = True, ref: str = "ZD-1"
) -> Evaluation:
    rubric = db.scalar(select(Rubric).where(Rubric.campaign_id == campaign.id)) or make_rubric(
        db, campaign
    )
    interaction = add_interaction(db, campaign, SECRET_TEXT, "Ana <Admin>")
    interaction.external_id = ref
    evaluation = Evaluation(
        campaign_id=campaign.id,
        interaction_id=interaction.id,
        rubric_id=rubric.id,
        ai_scores={},
        ai_total=22.5,
        alerts=[
            {
                "type": "sensitive_data_request",
                "severity": "high" if high else "low",
                "evidence": SECRET_TEXT,
            }
        ],
        status="pending",
        created_at=created,
    )
    db.add(evaluation)
    db.commit()
    return evaluation


@pytest.fixture
def connected(db: Session) -> Campaign:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    slack.connect(db, campaign, WEBHOOK, _staff(db), NOW - timedelta(hours=1))
    return campaign


def test_only_slack_webhooks_are_accepted() -> None:
    for bad in ("http://hooks.slack.com/services/x", "https://evil.test/hook", WEBHOOK + " x"):
        with pytest.raises(ValueError):
            slack.validate_webhook(bad)
    assert slack.validate_webhook(f"  {WEBHOOK} ") == WEBHOOK


def test_posts_one_digest_with_new_high_alerts_only(db: Session, connected: Campaign) -> None:
    _case(db, connected, NOW - timedelta(hours=2), ref="BEFORE-CONNECT")  # never posted
    _case(db, connected, NOW - timedelta(minutes=30), high=False, ref="LOW")  # not high
    _case(db, connected, NOW - timedelta(minutes=20), ref="ZD-1")
    _case(db, connected, NOW - timedelta(minutes=10), ref="ZD-2")
    sender = FakeSlack()

    assert slack.notify_new_alerts(db, connected, sender, "http://app.test", NOW) == 2
    url, payload = sender.sent[0]
    body = json.dumps(payload)
    assert url == WEBHOOK
    assert "2 new high-severity cases" in body and "ZD-1" in body and "ZD-2" in body
    assert "BEFORE-CONNECT" not in body and "LOW" not in body
    # Second run: nothing new, nothing posted.
    assert slack.notify_new_alerts(db, connected, sender, "http://app.test", NOW) == 0
    assert len(sender.sent) == 1


def test_message_has_no_conversation_text_and_is_escaped(db: Session, connected: Campaign) -> None:
    _case(db, connected, NOW - timedelta(minutes=5))
    sender = FakeSlack()
    slack.notify_new_alerts(db, connected, sender, "http://app.test", NOW)
    body = json.dumps(sender.sent[0][1])
    assert "4111" not in body and "card number" not in body
    assert "Ana &lt;Admin&gt;" in body


def test_long_nights_are_summarized(db: Session, connected: Campaign) -> None:
    for n in range(13):
        _case(db, connected, NOW - timedelta(minutes=50 - n), ref=f"ZD-{n}")
    sender = FakeSlack()
    assert slack.notify_new_alerts(db, connected, sender, "http://app.test", NOW) == 13
    assert "and 3 more" in json.dumps(sender.sent[0][1])


def test_failures_are_kept_retried_later_and_never_lose_cases(
    db: Session, connected: Campaign
) -> None:
    _case(db, connected, NOW - timedelta(minutes=5))
    assert slack.notify_new_alerts(db, connected, FakeSlack(fail=True), "http://a", NOW) == 0
    assert slack.status(connected).last_error and "no_service" in slack.status(connected).last_error
    working = FakeSlack()
    # Inside the back-off window it does not retry...
    assert (
        slack.notify_new_alerts(db, connected, working, "http://a", NOW + timedelta(minutes=5)) == 0
    )
    # ...after it, the same case is posted and the error clears.
    assert (
        slack.notify_new_alerts(db, connected, working, "http://a", NOW + timedelta(minutes=16))
        == 1
    )
    assert slack.status(connected).last_error is None


def test_campaigns_without_a_webhook_are_skipped(db: Session) -> None:
    campaign = make_campaign_with_user(db, "quiet", "ana.quiet")
    _case(db, campaign, NOW)
    assert slack.notify_new_alerts(db, campaign, FakeSlack(), "http://a", NOW) == 0


# ---------------------------------------------------------------- API


@pytest.fixture
def fake_sender() -> Iterator[FakeSlack]:
    sender = FakeSlack()
    app.dependency_overrides[get_slack_sender] = lambda: sender
    yield sender
    app.dependency_overrides.pop(get_slack_sender, None)


def test_api_never_returns_the_webhook(
    db: Session, client: TestClient, fake_sender: FakeSlack
) -> None:
    campaign = make_campaign_with_user(db, "acme", "ana.acme")
    make_staff(db, "dev.one", "developer")
    headers = staff_headers(client, "dev.one")
    url = f"/staff/campaigns/{campaign.id}/slack"

    assert (
        client.put(url, json={"webhook_url": "https://evil.test/x"}, headers=headers).status_code
        == 422
    )
    saved = client.put(url, json={"webhook_url": WEBHOOK}, headers=headers)
    assert saved.status_code == 200 and saved.json()["hint"] == "…1234"
    assert (
        "secretsecret" not in saved.text
        and "secretsecret" not in client.get(url, headers=headers).text
    )

    assert client.post(f"{url}/test", headers=headers).status_code == 204
    assert "is connected" in fake_sender.sent[0][1]["text"]

    assert client.delete(url, headers=headers).status_code == 204
    assert client.get(url, headers=headers).json()["configured"] is False
    assert client.post(f"{url}/test", headers=headers).status_code == 502
    assert client.get(url, headers=login_headers(client, "ana.acme")).status_code == 401


# ---------------------------------------------------------------- real HTTP sender


class _Hook(BaseHTTPRequestHandler):
    received: list[dict[str, Any]] = []
    reply = (200, b"ok")

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        length = int(self.headers["Content-Length"])
        _Hook.received.append(json.loads(self.rfile.read(length)))
        self.send_response(_Hook.reply[0])
        self.end_headers()
        self.wfile.write(_Hook.reply[1])

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def local_hook() -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), _Hook)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/services/T/B/x"
    server.shutdown()


def test_http_sender_posts_json_and_reports_slack_errors(local_hook: str) -> None:
    sender = slack.HttpSlackSender(timeout_seconds=5)
    _Hook.reply = (200, b"ok")
    sender.send(local_hook, {"text": "hello"})
    assert _Hook.received[-1] == {"text": "hello"}

    _Hook.reply = (404, b"no_service")
    with pytest.raises(slack.AlertError) as error:
        sender.send(local_hook, {"text": "hello"})
    assert "no_service" in str(error.value)
    assert "127.0.0.1" not in str(error.value)  # the webhook URL is a secret


def test_http_sender_reports_unreachable_hosts() -> None:
    with pytest.raises(slack.AlertError):
        slack.HttpSlackSender(timeout_seconds=1).send("http://127.0.0.1:9/hook", {"text": "x"})
