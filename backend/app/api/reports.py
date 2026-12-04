"""Daily report settings, preview and manual send (staff portal)."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.config import get_settings
from app.core.deps import CurrentStaff, DbSession
from app.db.models import Campaign, ReportRun
from app.reports.data import yesterday
from app.reports.mailer import EmailError, EmailSender, SmtpSender
from app.reports.service import (
    MAX_MANUAL_SENDS_PER_HOUR,
    ReportError,
    get_recipients,
    manual_sends_last_hour,
    recent_runs,
    render_for,
    send_report,
    set_recipients,
)
from app.schemas.report import (
    RecipientsIn,
    ReportPreviewOut,
    ReportRunOut,
    ReportSettingsOut,
    SendReportIn,
)

router = APIRouter(prefix="/staff/campaigns/{campaign_id}/reports", tags=["reports"])


def get_email_sender() -> EmailSender:
    """Overridden in tests with a fake sender."""
    try:
        return SmtpSender(get_settings())
    except EmailError as error:
        raise HTTPException(503, str(error)) from error


EmailSenderDep = Annotated[EmailSender, Depends(get_email_sender)]


def _campaign(db: DbSession, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    return campaign


def _run_out(run: ReportRun) -> ReportRunOut:
    return ReportRunOut.model_validate(run, from_attributes=True)


def _check_date(report_date: date) -> date:
    if report_date > yesterday(get_settings().report_timezone):
        raise HTTPException(422, "Pick a day that has already ended")
    return report_date


@router.get("", response_model=ReportSettingsOut)
def report_settings(campaign_id: int, staff: CurrentStaff, db: DbSession) -> ReportSettingsOut:
    campaign = _campaign(db, campaign_id)
    settings = get_settings()
    return ReportSettingsOut(
        recipients=get_recipients(campaign),
        send_time=settings.report_send_time,
        timezone=settings.report_timezone,
        email_configured=bool(settings.smtp_host),
        allowed_domains=settings.report_domain_list,
        recipients_changed_by=campaign.settings.get("report_recipients_changed_by"),
        recipients_changed_at=campaign.settings.get("report_recipients_changed_at"),
        default_date=yesterday(settings.report_timezone),
        runs=[_run_out(r) for r in recent_runs(db, campaign)],
    )


@router.put("/recipients", response_model=list[str])
def update_recipients(
    campaign_id: int, body: RecipientsIn, staff: CurrentStaff, db: DbSession
) -> list[str]:
    campaign = _campaign(db, campaign_id)
    try:
        return set_recipients(
            db,
            campaign,
            body.recipients,
            get_settings().report_domain_list,
            changed_by=staff.username,
        )
    except ReportError as error:
        raise HTTPException(error.status_code, error.message) from error


@router.get("/preview", response_model=ReportPreviewOut)
def preview(
    campaign_id: int,
    staff: CurrentStaff,
    db: DbSession,
    report_date: Annotated[date | None, Query(alias="date")] = None,
) -> ReportPreviewOut:
    campaign = _campaign(db, campaign_id)
    settings = get_settings()
    day = _check_date(report_date or yesterday(settings.report_timezone))
    email = render_for(db, campaign, day, settings)
    return ReportPreviewOut(report_date=day, subject=email.subject, html=email.html)


@router.post("/send", response_model=ReportRunOut)
def send_now(
    campaign_id: int,
    body: SendReportIn,
    staff: CurrentStaff,
    db: DbSession,
    sender: EmailSenderDep,
) -> ReportRunOut:
    campaign = _campaign(db, campaign_id)
    settings = get_settings()
    day = _check_date(body.report_date or yesterday(settings.report_timezone))
    if manual_sends_last_hour(db, campaign) >= MAX_MANUAL_SENDS_PER_HOUR:
        raise HTTPException(
            429,
            f"At most {MAX_MANUAL_SENDS_PER_HOUR} manual sends per hour for a campaign. "
            "Try again later.",
            headers={"Retry-After": "600"},
        )
    try:
        run = send_report(db, campaign, day, sender, settings, "manual", staff)
    except ReportError as error:
        raise HTTPException(error.status_code, error.message) from error
    return _run_out(run)
