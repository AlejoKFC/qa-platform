from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.reports import get_email_sender
from app.core.config import Settings, get_settings
from app.db.models import Campaign, Evaluation, Interaction, ReportRun, Rubric
from app.main import app
from app.reports.data import build_daily_report, day_window, yesterday
from app.reports.mailer import EmailError
from app.reports.render import render_report
from app.reports.service import (
    MAX_SCHEDULED_ATTEMPTS,
    ReportError,
    clean_recipients,
    run_scheduled,
    send_report,
    set_recipients,
)
from tests.helpers import (
    get_agent,
    login_headers,
    make_campaign_with_user,
    make_rubric,
    make_staff,
    staff_headers,
)

TZ = "America/Bogota"
DAY = date(2026, 12, 1)
SECRET_TEXT = "Customer: my card is 4111 and my address is 12 Secret St"


class FakeSender:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[EmailMessage] = []
        self.fail = fail

    def send(self, message: EmailMessage) -> None:
        if self.fail:
            raise EmailError("Could not send through smtp.test: connection refused")
        self.sent.append(message)


def _settings(**overrides: object) -> Settings:
    base = get_settings().model_dump()
    base.update(report_timezone=TZ, report_send_time="07:00", smtp_host="smtp.test")
    base.update(overrides)
    return Settings(**base)


def _local(day: date, hour: int) -> datetime:
    """A moment of a Bogotá day (UTC-5, no daylight saving) expressed in UTC."""
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC) + timedelta(hours=5)


def _evaluated(
    db: Session,
    campaign: Campaign,
    rubric: Rubric,
    agent: str,
    when: datetime,
    identity: int,
    closing: int,
    alerts: list[dict[str, str]] | None = None,
    external_id: str | None = None,
) -> Interaction:
    interaction = Interaction(
        campaign_id=campaign.id,
        agent_id=get_agent(db, campaign, agent).id,
        channel="chat",
        content=SECRET_TEXT,
        occurred_at=when,
        external_id=external_id,
    )
    db.add(interaction)
    db.commit()
    db.add(
        Evaluation(
            campaign_id=campaign.id,
            interaction_id=interaction.id,
            rubric_id=rubric.id,
            ai_scores={
                "verifies_identity": {
                    "score": identity,
                    "evidence": "x",
                    "applicable": True,
                    "quotes": [SECRET_TEXT],
                },
                "closing": {"score": closing, "evidence": "y", "applicable": True},
            },
            ai_total=round((60 * identity + 40 * closing) / 100, 1),
            alerts=alerts or [],
            status="pending",
            provider="test",
        )
    )
    db.commit()
    return interaction


@pytest.fixture
def campaign(db: Session) -> Campaign:
    found = make_campaign_with_user(db, "acme", "ana.acme")
    rubric = make_rubric(db, found)
    high = [{"type": "critical_criterion_failed", "severity": "high", "evidence": SECRET_TEXT}]
    _evaluated(db, found, rubric, "Ana Good", _local(DAY, 9), 95, 90)
    _evaluated(db, found, rubric, "Ana Good", _local(DAY, 10), 90, 85)
    _evaluated(db, found, rubric, "Bo Weak", _local(DAY, 11), 40, 50, external_id="ZD-77")
    _evaluated(db, found, rubric, "Bo Weak", _local(DAY, 23), 20, 90, high, external_id="ZD-78")
    # Outside the day (Bogotá): must not count.
    _evaluated(db, found, rubric, "Ana Good", _local(DAY + timedelta(days=1), 0), 10, 10)
    _evaluated(db, found, rubric, "Ana Good", _local(DAY - timedelta(days=1), 23), 10, 10)
    # Interaction without analysis: lowers coverage.
    db.add(
        Interaction(
            campaign_id=found.id,
            agent_id=get_agent(db, found, "Ana Good").id,
            channel="ticket",
            content="pending",
            occurred_at=_local(DAY, 12),
        )
    )
    db.commit()
    return found


# ---------------------------------------------------------------- data


def test_day_window_uses_the_report_timezone() -> None:
    start, end = day_window(DAY, TZ)
    assert start == datetime(2026, 12, 1, 5, tzinfo=UTC)
    assert end - start == timedelta(days=1)


def test_yesterday_is_local() -> None:
    # 03:00 UTC on Dec 2 is still Dec 1 in Bogotá, so "yesterday" is Nov 30.
    assert yesterday(TZ, datetime(2026, 12, 2, 3, tzinfo=UTC)) == date(2026, 11, 30)


def test_report_counts_only_that_day(db: Session, campaign: Campaign) -> None:
    report = build_daily_report(db, campaign, DAY, TZ)
    assert report.interactions == 5
    assert report.analyzed == 4
    assert report.coverage == 80.0
    assert report.with_high_alerts == 1
    assert report.backlog_pending == 6  # backlog is the whole queue, not just that day


def test_report_lists_the_worst_cases_first(db: Session, campaign: Campaign) -> None:
    report = build_daily_report(db, campaign, DAY, TZ)
    assert [item.reference for item in report.attention] == ["ZD-78", "ZD-77"]
    assert report.attention[0].alert_types == ["critical_criterion_failed"]
    assert report.failed_criteria[0].name == "verifies_identity"
    assert report.failed_criteria[0].failures == 2
    assert [a.name for a in report.agents_to_coach] == ["Bo Weak"]


def test_report_never_mixes_campaigns(db: Session, campaign: Campaign) -> None:
    other = make_campaign_with_user(db, "other", "ana.other")
    other_rubric = make_rubric(db, other)
    _evaluated(db, other, other_rubric, "Other Agent", _local(DAY, 9), 0, 0)
    report = build_daily_report(db, campaign, DAY, TZ)
    assert report.interactions == 5
    assert "Other Agent" not in [item.agent_name for item in report.attention]


def test_email_has_no_conversation_text(db: Session, campaign: Campaign) -> None:
    email = render_report(build_daily_report(db, campaign, DAY, TZ), "http://app.test")
    for body in (email.html, email.text):
        assert "Secret St" not in body
        assert "4111" not in body
        assert "ZD-78" in body
    assert "Daily report for Tue, Dec 1, 2026" in email.subject


def test_email_escapes_html(db: Session) -> None:
    campaign = make_campaign_with_user(db, "xss", "ana.xss")
    campaign.name = "<script>alert(1)</script>"
    db.commit()
    email = render_report(build_daily_report(db, campaign, DAY, TZ), "http://app.test")
    assert "<script>" not in email.html
    assert "&lt;script&gt;" in email.html


def test_empty_day_still_renders(db: Session) -> None:
    campaign = make_campaign_with_user(db, "quiet", "ana.quiet")
    report = build_daily_report(db, campaign, DAY, TZ)
    assert report.is_empty and not report.has_rubric
    email = render_report(report, "http://app.test")
    assert "No interactions or reviews" in email.text


# ---------------------------------------------------------------- recipients and sending


def test_recipients_are_validated_and_deduplicated() -> None:
    assert clean_recipients([" Lead@Acme.com", "lead@acme.com", "", "qa@acme.co"]) == [
        "lead@acme.com",
        "qa@acme.co",
    ]
    with pytest.raises(ReportError):
        clean_recipients(["not-an-email"])
    with pytest.raises(ReportError):
        clean_recipients(["a@b.com, c@d.com"])


def test_send_report_records_the_run(db: Session, campaign: Campaign) -> None:
    set_recipients(db, campaign, ["lead@acme.com", "qa@acme.com"])
    sender = FakeSender()
    run = send_report(db, campaign, DAY, sender, _settings())
    assert run.status == "sent" and run.trigger == "manual"
    message = sender.sent[0]
    assert message["Bcc"] == "lead@acme.com, qa@acme.com"
    assert "lead@acme.com" not in (message["To"] or "")


def test_failed_send_is_recorded_not_raised(db: Session, campaign: Campaign) -> None:
    set_recipients(db, campaign, ["lead@acme.com"])
    run = send_report(db, campaign, DAY, FakeSender(fail=True), _settings())
    assert run.status == "failed"
    assert run.error and "connection refused" in run.error


def test_send_requires_recipients(db: Session, campaign: Campaign) -> None:
    with pytest.raises(ReportError) as error:
        send_report(db, campaign, DAY, FakeSender(), _settings())
    assert error.value.status_code == 409


# ---------------------------------------------------------------- automatic run


def test_scheduler_waits_for_the_send_time(db: Session, campaign: Campaign) -> None:
    set_recipients(db, campaign, ["lead@acme.com"])
    sender = FakeSender()
    assert run_scheduled(db, sender, _settings(), _local(DAY + timedelta(days=1), 6)) == []
    assert sender.sent == []


def test_scheduler_sends_once_per_day(db: Session, campaign: Campaign) -> None:
    set_recipients(db, campaign, ["lead@acme.com"])
    sender = FakeSender()
    morning = _local(DAY + timedelta(days=1), 7)
    first = run_scheduled(db, sender, _settings(), morning)
    second = run_scheduled(db, sender, _settings(), morning + timedelta(minutes=1))
    assert [r.outcome for r in first] == ["sent"]
    assert [r.outcome for r in second] == ["already_sent"]
    assert len(sender.sent) == 1
    run = db.scalars(select(ReportRun)).one()
    assert run.report_date == DAY and run.trigger == "scheduled"


def test_scheduler_skips_campaigns_without_recipients(db: Session, campaign: Campaign) -> None:
    results = run_scheduled(db, FakeSender(), _settings(), _local(DAY + timedelta(days=1), 8))
    assert [r.outcome for r in results] == ["no_recipients"]


def test_scheduler_gives_up_after_repeated_failures(db: Session, campaign: Campaign) -> None:
    set_recipients(db, campaign, ["lead@acme.com"])
    broken = FakeSender(fail=True)
    morning = _local(DAY + timedelta(days=1), 7)
    for minute in range(MAX_SCHEDULED_ATTEMPTS):
        run_scheduled(db, broken, _settings(), morning + timedelta(minutes=minute))
    results = run_scheduled(db, broken, _settings(), morning + timedelta(minutes=10))
    assert [r.outcome for r in results] == ["gave_up"]


# ---------------------------------------------------------------- API


@pytest.fixture
def fake_sender() -> Iterator[FakeSender]:
    sender = FakeSender()
    app.dependency_overrides[get_email_sender] = lambda: sender
    yield sender
    app.dependency_overrides.pop(get_email_sender, None)


def test_staff_can_configure_preview_and_send(
    db: Session, client: TestClient, campaign: Campaign, fake_sender: FakeSender
) -> None:
    make_staff(db, "dev.one", "developer")
    headers = staff_headers(client, "dev.one")
    base = f"/staff/campaigns/{campaign.id}/reports"

    bad = client.put(f"{base}/recipients", json={"recipients": ["nope"]}, headers=headers)
    assert bad.status_code == 422
    saved = client.put(
        f"{base}/recipients", json={"recipients": ["Lead@Acme.com"]}, headers=headers
    )
    assert saved.json() == ["lead@acme.com"]

    preview = client.get(f"{base}/preview", params={"date": DAY.isoformat()}, headers=headers)
    assert preview.status_code == 200
    assert "ZD-78" in preview.json()["html"]

    sent = client.post(f"{base}/send", json={"report_date": DAY.isoformat()}, headers=headers)
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "sent"
    assert len(fake_sender.sent) == 1

    listing = client.get(base, headers=headers).json()
    assert listing["recipients"] == ["lead@acme.com"]
    assert listing["runs"][0]["trigger"] == "manual"


def test_future_days_cannot_be_sent(
    db: Session, client: TestClient, campaign: Campaign, fake_sender: FakeSender
) -> None:
    make_staff(db, "boss.one", "manager")
    headers = staff_headers(client, "boss.one")
    today = date.today() + timedelta(days=1)
    response = client.post(
        f"/staff/campaigns/{campaign.id}/reports/send",
        json={"report_date": today.isoformat()},
        headers=headers,
    )
    assert response.status_code == 422


def test_analysts_cannot_use_report_endpoints(client: TestClient, campaign: Campaign) -> None:
    headers = login_headers(client, "ana.acme")
    response = client.get(f"/staff/campaigns/{campaign.id}/reports", headers=headers)
    assert response.status_code == 401
