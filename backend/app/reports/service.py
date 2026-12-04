"""Daily report: who receives it, sending it, and the automatic run."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Campaign, ReportRun, StaffUser
from app.jobs import schedule
from app.reports.data import build_daily_report, yesterday
from app.reports.mailer import EmailError, EmailSender, build_message
from app.reports.render import RenderedEmail, render_report

MAX_RECIPIENTS = 20
MAX_SCHEDULED_ATTEMPTS = 3  # a failing SMTP server is retried, but not forever
_EMAIL = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}$")


class ReportError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


# ---------------------------------------------------------------- recipients


def get_recipients(campaign: Campaign) -> list[str]:
    return list(campaign.settings.get("report_recipients", []))


def _domain_allowed(email: str, allowed_domains: list[str]) -> bool:
    domain = email.rsplit("@", 1)[1]
    return any(domain == d or domain.endswith(f".{d}") for d in allowed_domains)


def clean_recipients(raw: list[str], allowed_domains: list[str] | None = None) -> list[str]:
    """Valid, unique, lowercase emails. With `allowed_domains`, only those domains (and their
    subdomains) are accepted: agent performance data must not leave the company by mistake."""
    cleaned: list[str] = []
    for value in raw:
        email = value.strip().lower()
        if not email:
            continue
        if len(email) > 254 or not _EMAIL.match(email):
            raise ReportError(422, f"'{value.strip()}' is not a valid email address")
        if allowed_domains and not _domain_allowed(email, allowed_domains):
            raise ReportError(
                422, f"'{email}' is outside the allowed domains ({', '.join(allowed_domains)})"
            )
        if email not in cleaned:
            cleaned.append(email)
    if len(cleaned) > MAX_RECIPIENTS:
        raise ReportError(422, f"Use at most {MAX_RECIPIENTS} recipients")
    return cleaned


def set_recipients(
    db: Session,
    campaign: Campaign,
    raw: list[str],
    allowed_domains: list[str] | None = None,
    changed_by: str | None = None,
    now: datetime | None = None,
) -> list[str]:
    recipients = clean_recipients(raw, allowed_domains)
    # JSONB: reassign the dict so SQLAlchemy detects the change. Who changed it is kept (audit).
    campaign.settings = {
        **campaign.settings,
        "report_recipients": recipients,
        "report_recipients_changed_by": changed_by,
        "report_recipients_changed_at": (now or datetime.now(UTC)).isoformat(),
    }
    db.commit()
    return recipients


MAX_MANUAL_SENDS_PER_HOUR = 5


def manual_sends_last_hour(db: Session, campaign: Campaign, now: datetime | None = None) -> int:
    since = (now or datetime.now(UTC)) - timedelta(hours=1)
    return len(
        db.scalars(
            select(ReportRun.id).where(
                ReportRun.campaign_id == campaign.id,
                ReportRun.trigger == "manual",
                ReportRun.created_at >= since,
            )
        ).all()
    )


# ---------------------------------------------------------------- render and send


def render_for(
    db: Session, campaign: Campaign, report_date: date, settings: Settings
) -> RenderedEmail:
    report = build_daily_report(db, campaign, report_date, settings.report_timezone)
    return render_report(report, settings.app_base_url)


def send_report(
    db: Session,
    campaign: Campaign,
    report_date: date,
    sender: EmailSender,
    settings: Settings,
    trigger: str = "manual",
    requested_by: StaffUser | None = None,
) -> ReportRun:
    """Builds and sends one report. Always leaves a ReportRun row, sent or failed."""
    if campaign.status != "active":
        raise ReportError(409, "Reports are only sent for active campaigns")
    recipients = get_recipients(campaign)
    if not recipients:
        raise ReportError(409, "Add at least one recipient before sending the report")

    run = ReportRun(
        campaign_id=campaign.id,
        report_date=report_date,
        trigger=trigger,
        status="sent",
        recipients=recipients,
        requested_by_id=requested_by.id if requested_by else None,
    )
    try:
        email = render_for(db, campaign, report_date, settings)
        sender.send(build_message(email, settings.report_from, recipients))
    except EmailError as error:
        run.status = "failed"
        run.error = str(error)[:500]
    db.add(run)
    db.commit()
    return run


def recent_runs(db: Session, campaign: Campaign, limit: int = 10) -> list[ReportRun]:
    return list(
        db.scalars(
            select(ReportRun)
            .where(ReportRun.campaign_id == campaign.id)
            .order_by(ReportRun.created_at.desc(), ReportRun.id.desc())
            .limit(limit)
        )
    )


# ---------------------------------------------------------------- automatic run


@dataclass
class ScheduledResult:
    campaign: str
    outcome: str  # sent | failed | already_sent | gave_up | no_recipients


def is_due(settings: Settings, now: datetime) -> bool:
    """True once today's local send time has passed (so a restart still sends the report)."""
    return schedule.is_due(settings.report_timezone, settings.report_send_time, now)


def run_scheduled(
    db: Session, sender: EmailSender, settings: Settings, now: datetime | None = None
) -> list[ScheduledResult]:
    """Sends yesterday's report to every active campaign that has not received it yet.

    Safe to call every minute: it does nothing before the send time or after a successful send.
    """
    now = now or datetime.now(UTC)
    if not is_due(settings, now):
        return []
    report_date = yesterday(settings.report_timezone, now)
    results: list[ScheduledResult] = []
    campaigns = db.scalars(
        select(Campaign).where(Campaign.status == "active").order_by(Campaign.id)
    )
    for campaign in campaigns:
        results.append(
            ScheduledResult(
                campaign.slug, _scheduled_one(db, campaign, report_date, sender, settings)
            )
        )
    return results


def _scheduled_one(
    db: Session, campaign: Campaign, report_date: date, sender: EmailSender, settings: Settings
) -> str:
    if not get_recipients(campaign):
        return "no_recipients"
    runs = list(
        db.scalars(
            select(ReportRun).where(
                ReportRun.campaign_id == campaign.id,
                ReportRun.report_date == report_date,
                ReportRun.trigger == "scheduled",
            )
        )
    )
    if any(r.status == "sent" for r in runs):
        return "already_sent"
    if len(runs) >= MAX_SCHEDULED_ATTEMPTS:
        return "gave_up"
    try:
        run = send_report(db, campaign, report_date, sender, settings, trigger="scheduled")
    except IntegrityError:
        # Another scheduler process recorded the same day first. Run ONE scheduler: the index
        # keeps the history consistent, but it cannot unsend an email.
        db.rollback()
        return "already_sent"
    return run.status
