from datetime import date, datetime

from pydantic import BaseModel, Field


class ReportRunOut(BaseModel):
    id: int
    report_date: date
    trigger: str
    status: str
    recipients: list[str]
    error: str | None
    created_at: datetime


class ReportSettingsOut(BaseModel):
    recipients: list[str]
    send_time: str
    timezone: str
    email_configured: bool
    allowed_domains: list[str]  # empty = any domain
    recipients_changed_by: str | None
    recipients_changed_at: str | None
    default_date: date  # "yesterday" in the report timezone
    runs: list[ReportRunOut]


class RecipientsIn(BaseModel):
    recipients: list[str] = Field(max_length=50)


class SendReportIn(BaseModel):
    report_date: date | None = None


class ReportPreviewOut(BaseModel):
    report_date: date
    subject: str
    html: str
