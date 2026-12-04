from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.ai.schemas import Criterion


class StaffMeOut(BaseModel):
    username: str
    display_name: str
    role: Literal["developer", "manager"]


class CampaignBasicsIn(BaseModel):
    name: str = Field(max_length=120)
    department: str = Field(max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    channels: list[Literal["chat", "ticket"]] = Field(min_length=1)
    language: Literal["en", "es"] = "en"
    primary_color: str | None = None


class UploadOut(BaseModel):
    id: int
    filename: str
    size_bytes: int
    sha256: str
    analysis_status: Literal["pending", "succeeded", "failed"]
    analysis_method: str | None
    analysis_error: str | None
    analysis_hints: list[str]
    criteria: list[Criterion] | None
    warnings: list[str]
    created_at: datetime


class RubricOut(BaseModel):
    version: int
    status: str
    source_filename: str | None
    analysis_method: str | None
    criteria: list[Criterion]


class AnalystOut(BaseModel):
    username: str
    is_active: bool
    created_at: datetime


class ReviewInfoOut(BaseModel):
    requested_by: str | None
    requested_at: datetime | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_note: str | None


class CampaignListItem(BaseModel):
    id: int
    slug: str
    name: str
    department: str | None
    status: str
    channels: list[str]
    primary_color: str | None
    analysts_count: int
    created_at: datetime


class CampaignOverviewOut(BaseModel):
    """Counts only: staff never see conversations."""

    interactions: int
    analyzed: int
    awaiting_decision: int
    reviewed: int
    last_import_at: datetime | None
    last_import_by: str | None
    report_recipients: int
    slack_connected: bool


class CampaignDetail(CampaignListItem):
    overview: CampaignOverviewOut | None = None  # only for active campaigns
    description: str | None
    language: str
    latest_upload: UploadOut | None
    active_rubric: RubricOut | None
    analysts: list[AnalystOut]
    review: ReviewInfoOut


class RejectIn(BaseModel):
    note: str = Field(max_length=1000)


class NewAnalystIn(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)
