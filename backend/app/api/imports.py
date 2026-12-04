"""Interaction imports from the staff portal (developers only).

Staff never see conversations: the response only carries counts, row numbers and reasons,
never the text of a row.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict

from app.core.config import get_settings
from app.core.deps import CurrentStaff, DbSession, Developer
from app.db.models import Campaign, ImportBatch
from app.ingest.csv_source import MAX_FILE_BYTES, FileError, parse_csv
from app.ingest.service import ImportSummary, ingest, recent_batches

router = APIRouter(prefix="/staff/campaigns/{campaign_id}/imports", tags=["imports"])


class ImportResultOut(BaseModel):
    dry_run: bool
    rows: int
    imported: int
    skipped_existing: int
    new_agents: list[str]
    errors: int
    error_messages: list[str]
    redactions: dict[str, int]
    batch_id: int | None


class ImportBatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str | None
    rows: int
    imported: int
    skipped_existing: int
    errors: int
    new_agents: int
    redactions: dict[str, int]
    created_by: str
    created_at: datetime


def _active_campaign(db: DbSession, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    if campaign.status != "active":
        raise HTTPException(409, "Interactions can be imported once the campaign is active")
    return campaign


def _result(summary: ImportSummary) -> ImportResultOut:
    return ImportResultOut(
        dry_run=summary.dry_run,
        rows=summary.rows,
        imported=summary.imported,
        skipped_existing=summary.skipped_existing,
        new_agents=summary.new_agents,
        errors=summary.errors,
        error_messages=summary.error_messages,
        redactions=dict(summary.redactions),
        batch_id=summary.batch_id,
    )


@router.post("", response_model=ImportResultOut)
def import_interactions(
    campaign_id: int,
    file: Annotated[UploadFile, File()],
    staff: Developer,
    db: DbSession,
    dry_run: Annotated[bool, Query()] = False,
) -> ImportResultOut:
    """`dry_run=true` checks the file and reports what would happen without saving anything."""
    campaign = _active_campaign(db, campaign_id)
    raw = file.file.read(MAX_FILE_BYTES + 1)  # read one byte more to detect large files
    try:
        rows = parse_csv(raw)
    except FileError as error:
        raise HTTPException(error.status, str(error)) from error
    summary = ingest(
        db,
        campaign,
        rows,
        created_by=staff.username,
        timezone=get_settings().report_timezone,
        filename=file.filename,
        raw=raw,
        dry_run=dry_run,
    )
    return _result(summary)


@router.get("", response_model=list[ImportBatchOut])
def list_imports(campaign_id: int, staff: CurrentStaff, db: DbSession) -> list[ImportBatch]:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    return recent_batches(db, campaign)
