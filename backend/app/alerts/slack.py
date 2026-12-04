"""Immediate Slack alerts for high-severity cases.

Each campaign can connect one Slack Incoming Webhook (its own channel). Every minute the scheduler
posts ONE message per campaign with the new high-severity analyses since the last post, so a busy
night produces a digest instead of a flood. Same privacy rule as the email report: no
conversation text, quotes or customer data; only the case reference, agent, score and alert
types. The webhook URL is a secret: it is never returned by the API or written to logs.
"""

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.core.scope import scoped_select
from app.db.models import Agent, Campaign, Evaluation, Interaction, StaffUser

WEBHOOK_PREFIX = "https://hooks.slack.com/services/"
MAX_WEBHOOK_LENGTH = 300
MAX_CASES_PER_MESSAGE = 10
RETRY_AFTER_ERROR = timedelta(minutes=15)  # a broken webhook is not hit every minute


class AlertError(Exception):
    pass


class SlackSender(Protocol):
    def send(self, url: str, payload: dict[str, Any]) -> None: ...


class HttpSlackSender:
    """Posts to an Incoming Webhook. Slack answers 200 "ok", or 4xx with an error code."""

    def __init__(self, timeout_seconds: float = 10) -> None:
        self._timeout = timeout_seconds

    def send(self, url: str, payload: dict[str, Any]) -> None:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                response.read(100)
        except urllib.error.HTTPError as error:
            code = error.read(100).decode(errors="replace").strip() or "no details"
            raise AlertError(f"Slack rejected the message ({error.code}: {code})") from error
        except (urllib.error.URLError, OSError) as error:
            reason = getattr(error, "reason", error)
            raise AlertError(f"Could not reach Slack ({reason})") from error


# ---------------------------------------------------------------- configuration


@dataclass
class SlackStatus:
    configured: bool
    hint: str | None  # last characters of the webhook, to recognize it
    connected_at: str | None
    last_sent_at: str | None
    last_error: str | None


def _config(campaign: Campaign) -> dict[str, Any]:
    return dict(campaign.settings.get("slack", {}))


def _save(db: Session, campaign: Campaign, config: dict[str, Any] | None) -> None:
    settings = {k: v for k, v in campaign.settings.items() if k != "slack"}
    if config is not None:
        settings["slack"] = config
    campaign.settings = settings  # reassign so SQLAlchemy sees the JSONB change
    db.commit()


def validate_webhook(url: str) -> str:
    url = url.strip()
    if not url.startswith(WEBHOOK_PREFIX) or len(url) > MAX_WEBHOOK_LENGTH or " " in url:
        raise ValueError(f"Paste a Slack Incoming Webhook URL (it starts with {WEBHOOK_PREFIX})")
    return url


def connect(db: Session, campaign: Campaign, url: str, staff: StaffUser, now: datetime) -> None:
    """Only analyses created from now on are posted: connecting never floods the channel."""
    _save(
        db,
        campaign,
        {
            "webhook_url": validate_webhook(url),
            "connected_at": now.isoformat(),
            "connected_by": staff.username,
        },
    )


def disconnect(db: Session, campaign: Campaign) -> None:
    _save(db, campaign, None)


def status(campaign: Campaign) -> SlackStatus:
    config = _config(campaign)
    url = config.get("webhook_url")
    return SlackStatus(
        configured=bool(url),
        hint=f"…{url[-4:]}" if url else None,
        connected_at=config.get("connected_at"),
        last_sent_at=config.get("last_sent_at"),
        last_error=config.get("last_error"),
    )


# ---------------------------------------------------------------- messages


def _escape(text: str) -> str:
    """Slack mrkdwn control characters."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@dataclass
class AlertCase:
    reference: str
    channel: str
    agent_name: str
    score: float | None
    alert_types: list[str]


def build_message(campaign_name: str, cases: list[AlertCase], app_url: str) -> dict[str, Any]:
    shown = cases[:MAX_CASES_PER_MESSAGE]
    title = (
        f"{len(cases)} new high-severity case{'s' if len(cases) != 1 else ''} in {campaign_name}"
    )
    lines = []
    for case in shown:
        score = "no score" if case.score is None else f"score {case.score:g}"
        alerts = ", ".join(t.replace("_", " ") for t in case.alert_types) or "high alert"
        lines.append(
            f"• *{_escape(case.reference)}* ({_escape(case.channel)}) · "
            f"{_escape(case.agent_name)} · {score} · {_escape(alerts)}"
        )
    if len(cases) > len(shown):
        lines.append(f"…and {len(cases) - len(shown)} more in the review queue.")
    return {
        "text": f":rotating_light: {_escape(title)}",  # fallback for notifications
        "blocks": [
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f":rotating_light: *{_escape(title)}*"},
            },
            {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}},
            {
                "type": "context",
                "elements": [
                    {
                        "type": "mrkdwn",
                        "text": f"<{app_url}|Open the review queue> · AI proposals until an "
                        "analyst reviews them · no conversation text is shared here",
                    }
                ],
            },
        ],
    }


def test_message(campaign_name: str) -> dict[str, Any]:
    text = (
        f":white_check_mark: QA Platform is connected. High-severity cases from "
        f"*{_escape(campaign_name)}* will be posted here."
    )
    return {"text": text}


# ---------------------------------------------------------------- sending


def _new_cases(
    db: Session, campaign: Campaign, since: datetime
) -> list[tuple[Evaluation, AlertCase]]:
    rows = db.execute(
        scoped_select(Evaluation, campaign.id)
        .add_columns(Interaction, Agent.full_name)
        .join(
            Interaction,
            and_(
                Interaction.id == Evaluation.interaction_id,
                Interaction.campaign_id == Evaluation.campaign_id,
            ),
        )
        .join(
            Agent,
            and_(Agent.id == Interaction.agent_id, Agent.campaign_id == Interaction.campaign_id),
        )
        .where(
            Evaluation.alerts.contains([{"severity": "high"}]),
            Evaluation.slack_notified_at.is_(None),
            Evaluation.created_at >= since,
        )
        .order_by(Evaluation.created_at, Evaluation.id)
    ).all()
    return [
        (
            evaluation,
            AlertCase(
                reference=interaction.external_id or f"#{interaction.id}",
                channel=interaction.channel,
                agent_name=agent_name,
                score=evaluation.final_total
                if evaluation.final_total is not None
                else evaluation.ai_total,
                alert_types=sorted(
                    {
                        str(a.get("type", "alert"))
                        for a in evaluation.alerts
                        if a.get("severity") == "high"
                    }
                ),
            ),
        )
        for evaluation, interaction, agent_name in rows
    ]


def notify_new_alerts(
    db: Session, campaign: Campaign, sender: SlackSender, app_url: str, now: datetime | None = None
) -> int:
    """Posts the new high-severity cases of one campaign. Returns how many were posted."""
    now = now or datetime.now(UTC)
    config = _config(campaign)
    url = config.get("webhook_url")
    if not url or campaign.status != "active":
        return 0
    if (failed := config.get("last_error_at")) and now - datetime.fromisoformat(
        failed
    ) < RETRY_AFTER_ERROR:
        return 0
    found = _new_cases(db, campaign, datetime.fromisoformat(config["connected_at"]))
    if not found:
        return 0
    try:
        sender.send(url, build_message(campaign.name, [case for _, case in found], app_url))
    except AlertError as error:
        config.update(last_error=str(error)[:300], last_error_at=now.isoformat())
        _save(db, campaign, config)
        return 0
    for evaluation, _ in found:
        evaluation.slack_notified_at = now
    config.update(last_sent_at=now.isoformat(), last_error=None, last_error_at=None)
    _save(db, campaign, config)
    return len(found)


def notify_all(
    db: Session, sender: SlackSender, app_url: str, now: datetime | None = None
) -> dict[str, int]:
    posted: dict[str, int] = {}
    for campaign in db.scalars(select(Campaign).where(Campaign.status == "active")):
        if count := notify_new_alerts(db, campaign, sender, app_url, now):
            posted[campaign.slug] = count
    return posted


def send_test(campaign: Campaign, sender: SlackSender) -> None:
    url = _config(campaign).get("webhook_url")
    if not url:
        raise AlertError("Connect a Slack webhook first")
    sender.send(url, test_message(campaign.name))
