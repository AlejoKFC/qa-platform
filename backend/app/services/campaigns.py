"""Flujo de alta de una campaña: borrador -> rúbrica analizada -> aprobación -> activa."""

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.ai.providers.base import LLMProvider
from app.db.models import CHANNELS, Campaign, Rubric, RubricUpload, StaffUser, User
from app.rubrics.analyzer import RubricAnalysisError, analyze
from app.rubrics.extract import ALLOWED_EXTENSIONS, MAX_FILE_BYTES
from app.services.admin import create_user

EDITABLE_STATUSES = ("draft", "rejected")
HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
LANGUAGES = ("en", "es")


class WorkflowError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _unique_slug(db: Session, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50] or "campaign"
    base = base if len(base) >= 2 else f"{base}-x"
    slug, n = base, 1
    while db.scalar(select(Campaign.id).where(Campaign.slug == slug)) is not None:
        n += 1
        slug = f"{base}-{n}"
    return slug


def _validate_basics(
    name: str, department: str, channels: list[str], language: str, color: str | None
) -> None:
    if not 3 <= len(name.strip()) <= 120:
        raise WorkflowError(422, "Campaign name must be 3-120 characters")
    if not 2 <= len(department.strip()) <= 120:
        raise WorkflowError(422, "Department must be 2-120 characters")
    if not channels or not set(channels) <= set(CHANNELS):
        raise WorkflowError(422, f"Choose at least one channel: {', '.join(CHANNELS)}")
    if language not in LANGUAGES:
        raise WorkflowError(422, f"Language must be one of: {', '.join(LANGUAGES)}")
    if color is not None and not HEX_COLOR.match(color):
        raise WorkflowError(422, "Color must look like #1f6f5c")


def create_draft(
    db: Session,
    *,
    name: str,
    department: str,
    description: str | None,
    channels: list[str],
    language: str,
    primary_color: str | None,
) -> Campaign:
    _validate_basics(name, department, channels, language, primary_color)
    campaign = Campaign(
        slug=_unique_slug(db, name),
        name=name.strip(),
        department=department.strip(),
        description=(description or "").strip() or None,
        language=language,
        status="draft",
        settings={"channels": [c for c in CHANNELS if c in channels]},
        branding={"primary_color": primary_color} if primary_color else {},
    )
    db.add(campaign)
    db.commit()
    return campaign


def update_basics(
    db: Session,
    campaign: Campaign,
    *,
    name: str,
    department: str,
    description: str | None,
    channels: list[str],
    language: str,
    primary_color: str | None,
) -> Campaign:
    _require_editable(campaign)
    _validate_basics(name, department, channels, language, primary_color)
    campaign.name = name.strip()
    campaign.department = department.strip()
    campaign.description = (description or "").strip() or None
    campaign.language = language
    campaign.settings = {**campaign.settings, "channels": [c for c in CHANNELS if c in channels]}
    campaign.branding = {"primary_color": primary_color} if primary_color else {}
    db.commit()
    return campaign


def _require_editable(campaign: Campaign) -> None:
    if campaign.status not in EDITABLE_STATUSES:
        raise WorkflowError(409, "This campaign can no longer be edited")


def latest_upload(db: Session, campaign_id: int) -> RubricUpload | None:
    return db.scalar(
        select(RubricUpload)
        .where(RubricUpload.campaign_id == campaign_id)
        .order_by(RubricUpload.id.desc())
    )


def _run_analysis(db: Session, upload: RubricUpload, provider: LLMProvider) -> RubricUpload:
    try:
        result = analyze(upload.filename, upload.content, provider)
    except RubricAnalysisError as error:
        upload.analysis_status, upload.analysis_error = "failed", error.message
        upload.analysis_hints, upload.criteria, upload.warnings = error.hints, None, []
    except Exception:  # noqa: BLE001 - los lectores de archivos de terceros pueden fallar de muchas formas
        upload.analysis_status = "failed"
        upload.analysis_error = "Something unexpected went wrong while reading this file."
        upload.analysis_hints, upload.criteria, upload.warnings = (
            ["Check the file and retry."],
            None,
            [],
        )
    else:
        upload.analysis_status, upload.analysis_error, upload.analysis_hints = "succeeded", None, []
        upload.analysis_method = result.method
        upload.criteria = [c.model_dump() for c in result.criteria]
        upload.warnings = result.warnings
    upload.analyzed_at = datetime.now(UTC)
    db.commit()
    return upload


def store_upload_and_analyze(
    db: Session,
    staff: StaffUser,
    campaign: Campaign,
    filename: str,
    content: bytes,
    provider: LLMProvider,
) -> RubricUpload:
    _require_editable(campaign)
    if len(content) > MAX_FILE_BYTES:
        raise WorkflowError(
            413, f"The file is too large (max {MAX_FILE_BYTES // (1024 * 1024)} MB)"
        )
    clean_name = Path(filename or "rubric").name[:255] or "rubric"
    if Path(clean_name).suffix.lower() not in ALLOWED_EXTENSIONS:
        raise WorkflowError(
            422, f"Unsupported file type. Supported: {', '.join(ALLOWED_EXTENSIONS)}"
        )
    upload = RubricUpload(
        campaign_id=campaign.id,
        filename=clean_name,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        content=content,
        uploaded_by_id=staff.id,
        analysis_status="pending",
        analysis_hints=[],
        warnings=[],
    )
    db.add(upload)
    db.flush()
    return _run_analysis(db, upload, provider)


def reanalyze(db: Session, campaign: Campaign, provider: LLMProvider) -> RubricUpload:
    _require_editable(campaign)
    upload = latest_upload(db, campaign.id)
    if upload is None:
        raise WorkflowError(409, "Upload a rubric file first")
    return _run_analysis(db, upload, provider)


def submit_for_approval(db: Session, staff: StaffUser, campaign: Campaign) -> Campaign:
    _require_editable(campaign)
    upload = latest_upload(db, campaign.id)
    if upload is None or upload.analysis_status != "succeeded":
        raise WorkflowError(
            409, "The rubric must be analyzed successfully before sending the request"
        )
    campaign.status = "pending_approval"
    campaign.requested_by_id = staff.id
    campaign.requested_at = datetime.now(UTC)
    campaign.reviewed_by_id = campaign.reviewed_at = None
    db.commit()
    return campaign


def approve(db: Session, manager: StaffUser, campaign: Campaign) -> Campaign:
    if campaign.status != "pending_approval":
        raise WorkflowError(409, "Only pending requests can be approved")
    if campaign.requested_by_id == manager.id:
        raise WorkflowError(403, "You cannot approve your own request")
    upload = latest_upload(db, campaign.id)
    if upload is None or upload.analysis_status != "succeeded" or not upload.criteria:
        raise WorkflowError(409, "This request has no successfully analyzed rubric")
    version = (
        db.scalar(select(func.max(Rubric.version)).where(Rubric.campaign_id == campaign.id)) or 0
    ) + 1
    db.add(
        Rubric(
            campaign_id=campaign.id,
            version=version,
            criteria=upload.criteria,
            status="active",
            source_filename=upload.filename,
            source_sha256=upload.sha256,
            analysis_method=upload.analysis_method,
        )
    )
    campaign.status = "active"
    campaign.reviewed_by_id, campaign.reviewed_at, campaign.review_note = (
        manager.id,
        datetime.now(UTC),
        None,
    )
    db.commit()
    return campaign


def reject(db: Session, manager: StaffUser, campaign: Campaign, note: str) -> Campaign:
    if campaign.status != "pending_approval":
        raise WorkflowError(409, "Only pending requests can be rejected")
    if campaign.requested_by_id == manager.id:
        raise WorkflowError(403, "You cannot review your own request")
    if not 3 <= len(note.strip()) <= 1000:
        raise WorkflowError(422, "Add a note (3-1000 characters) explaining what to fix")
    campaign.status = "rejected"
    campaign.reviewed_by_id, campaign.reviewed_at = manager.id, datetime.now(UTC)
    campaign.review_note = note.strip()
    db.commit()
    return campaign


def add_analyst(db: Session, campaign: Campaign, username: str, password: str) -> User:
    if campaign.status != "active":
        raise WorkflowError(409, "Analysts can only be added once the campaign is active")
    try:
        return create_user(db, username, password, campaign)
    except ValueError as error:
        raise WorkflowError(422, str(error)) from error


def analysts_count(db: Session, campaign_id: int) -> int:
    return (
        db.scalar(select(func.count()).select_from(User).where(User.campaign_id == campaign_id))
        or 0
    )


def delete_draft(db: Session, campaign: Campaign) -> None:
    """Only campaigns that never went live (draft or changes requested) can be deleted.

    They have no analysts, interactions or reports yet; their rubric uploads go with them.
    """
    if campaign.status not in EDITABLE_STATUSES:
        raise WorkflowError(409, "Only drafts and campaigns with changes requested can be deleted")
    if analysts_count(db, campaign.id):
        raise WorkflowError(409, "This campaign has analyst accounts; it cannot be deleted")
    db.execute(delete(Campaign).where(Campaign.id == campaign.id))  # the database cascades the rest
    db.commit()
