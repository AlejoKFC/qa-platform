from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy import Select, func, select

from app.ai.providers import get_provider
from app.ai.schemas import Criterion
from app.api.login_guard import ThrottleDep, guarded_login, refreshed_token
from app.core.config import get_settings
from app.core.deps import BearerToken, CurrentStaff, DbSession, Developer, Manager
from app.core.security import create_access_token
from app.db.models import Campaign, Evaluation, ImportBatch, Interaction, Rubric, StaffUser, User
from app.rubrics.extract import MAX_FILE_BYTES
from app.schemas.auth import LoginRequest, TokenResponse
from app.schemas.staff import (
    AnalystOut,
    CampaignBasicsIn,
    CampaignDetail,
    CampaignListItem,
    CampaignOverviewOut,
    NewAnalystIn,
    RejectIn,
    ReviewInfoOut,
    RubricOut,
    StaffMeOut,
    UploadOut,
)
from app.services import campaigns as workflow
from app.services.admin import enabled_channels
from app.services.campaigns import WorkflowError
from app.services.staff import authenticate_staff

router = APIRouter(prefix="/staff", tags=["staff"])


def _raise(error: WorkflowError) -> HTTPException:
    return HTTPException(error.status_code, error.message)


def _campaign_or_404(db: DbSession, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    return campaign


@router.post("/auth/login", response_model=TokenResponse)
def staff_login(
    body: LoginRequest, request: Request, db: DbSession, throttle: ThrottleDep
) -> TokenResponse:
    staff = guarded_login(
        throttle,
        request,
        "staff",
        body.username,
        lambda: authenticate_staff(db, body.username, body.password),
    )
    return TokenResponse(access_token=create_access_token(staff.id, kind="staff"))


@router.post("/auth/refresh", response_model=TokenResponse)
def staff_refresh(staff: CurrentStaff, token: BearerToken) -> TokenResponse:
    return TokenResponse(access_token=refreshed_token(token, staff.id, "staff"))


@router.get("/me", response_model=StaffMeOut)
def staff_me(staff: CurrentStaff) -> StaffMeOut:
    return StaffMeOut(username=staff.username, display_name=staff.display_name, role=staff.role)


def _list_item(db: DbSession, campaign: Campaign) -> CampaignListItem:
    return CampaignListItem(
        id=campaign.id,
        slug=campaign.slug,
        name=campaign.name,
        department=campaign.department,
        status=campaign.status,
        channels=enabled_channels(campaign),
        primary_color=campaign.branding.get("primary_color"),
        analysts_count=workflow.analysts_count(db, campaign.id),
        created_at=campaign.created_at,
    )


def _upload_out(upload) -> UploadOut | None:  # type: ignore[no-untyped-def]
    if upload is None:
        return None
    return UploadOut(
        id=upload.id,
        filename=upload.filename,
        size_bytes=upload.size_bytes,
        sha256=upload.sha256,
        analysis_status=upload.analysis_status,
        analysis_method=upload.analysis_method,
        analysis_error=upload.analysis_error,
        analysis_hints=upload.analysis_hints or [],
        criteria=[Criterion.model_validate(c) for c in upload.criteria]
        if upload.criteria
        else None,
        warnings=upload.warnings or [],
        created_at=upload.created_at,
    )


def _overview(db: DbSession, campaign: Campaign) -> CampaignOverviewOut:
    def count(query: Select[int]) -> int:
        return db.scalar(query) or 0

    evaluations = select(func.count(Evaluation.id)).where(Evaluation.campaign_id == campaign.id)
    last_import = db.scalar(
        select(ImportBatch)
        .where(ImportBatch.campaign_id == campaign.id)
        .order_by(ImportBatch.created_at.desc(), ImportBatch.id.desc())
    )
    return CampaignOverviewOut(
        interactions=count(
            select(func.count(Interaction.id)).where(Interaction.campaign_id == campaign.id)
        ),
        analyzed=count(evaluations),
        awaiting_decision=count(evaluations.where(Evaluation.status.in_(("pending", "on_hold")))),
        reviewed=count(evaluations.where(Evaluation.status.in_(("approved", "corrected")))),
        last_import_at=last_import.created_at if last_import else None,
        last_import_by=last_import.created_by if last_import else None,
        report_recipients=len(campaign.settings.get("report_recipients", [])),
        slack_connected=bool(campaign.settings.get("slack", {}).get("webhook_url")),
    )


def _detail(db: DbSession, campaign: Campaign) -> CampaignDetail:
    rubric = db.scalar(
        select(Rubric)
        .where(Rubric.campaign_id == campaign.id, Rubric.status == "active")
        .order_by(Rubric.version.desc())
    )
    analysts = db.scalars(
        select(User).where(User.campaign_id == campaign.id).order_by(User.username)
    )
    names = {
        s.id: s.display_name
        for s in db.scalars(
            select(StaffUser).where(
                StaffUser.id.in_(
                    [i for i in (campaign.requested_by_id, campaign.reviewed_by_id) if i]
                )
            )
        )
    }
    return CampaignDetail(
        **_list_item(db, campaign).model_dump(),
        overview=_overview(db, campaign) if campaign.status == "active" else None,
        description=campaign.description,
        language=campaign.language,
        latest_upload=_upload_out(workflow.latest_upload(db, campaign.id)),
        active_rubric=RubricOut(
            version=rubric.version,
            status=rubric.status,
            source_filename=rubric.source_filename,
            analysis_method=rubric.analysis_method,
            criteria=[Criterion.model_validate(c) for c in rubric.criteria],
        )
        if rubric
        else None,
        analysts=[
            AnalystOut(username=a.username, is_active=a.is_active, created_at=a.created_at)
            for a in analysts
        ],
        review=ReviewInfoOut(
            requested_by=names.get(campaign.requested_by_id or 0),
            requested_at=campaign.requested_at,
            reviewed_by=names.get(campaign.reviewed_by_id or 0),
            reviewed_at=campaign.reviewed_at,
            review_note=campaign.review_note,
        ),
    )


@router.get("/campaigns", response_model=list[CampaignListItem])
def list_campaigns(
    staff: CurrentStaff, db: DbSession, status: Annotated[str | None, Query()] = None
) -> list[CampaignListItem]:
    query = select(Campaign).order_by(Campaign.name)
    if status is not None:
        query = query.where(Campaign.status == status)
    return [_list_item(db, c) for c in db.scalars(query)]


@router.post("/campaigns", response_model=CampaignDetail, status_code=201)
def create_campaign(body: CampaignBasicsIn, staff: Developer, db: DbSession) -> CampaignDetail:
    try:
        campaign = workflow.create_draft(db, **body.model_dump())
    except WorkflowError as error:
        raise _raise(error) from error
    return _detail(db, campaign)


@router.get("/campaigns/{campaign_id}", response_model=CampaignDetail)
def campaign_detail(campaign_id: int, staff: CurrentStaff, db: DbSession) -> CampaignDetail:
    return _detail(db, _campaign_or_404(db, campaign_id))


@router.delete("/campaigns/{campaign_id}", status_code=204)
def delete_campaign(campaign_id: int, staff: Developer, db: DbSession) -> Response:
    try:
        workflow.delete_draft(db, _campaign_or_404(db, campaign_id))
    except WorkflowError as error:
        raise _raise(error) from error
    return Response(status_code=204)


@router.put("/campaigns/{campaign_id}", response_model=CampaignDetail)
def update_campaign(
    campaign_id: int, body: CampaignBasicsIn, staff: Developer, db: DbSession
) -> CampaignDetail:
    campaign = _campaign_or_404(db, campaign_id)
    try:
        workflow.update_basics(db, campaign, **body.model_dump())
    except WorkflowError as error:
        raise _raise(error) from error
    return _detail(db, campaign)


@router.post("/campaigns/{campaign_id}/rubric", response_model=UploadOut)
def upload_rubric(
    campaign_id: int, file: Annotated[UploadFile, File()], staff: Developer, db: DbSession
) -> UploadOut | None:
    campaign = _campaign_or_404(db, campaign_id)
    content = file.file.read(MAX_FILE_BYTES + 1)  # lee de más para detectar archivos grandes
    try:
        upload = workflow.store_upload_and_analyze(
            db, staff, campaign, file.filename or "rubric", content, get_provider(get_settings())
        )
    except WorkflowError as error:
        raise _raise(error) from error
    return _upload_out(upload)


@router.post("/campaigns/{campaign_id}/rubric/retry", response_model=UploadOut)
def retry_rubric(campaign_id: int, staff: Developer, db: DbSession) -> UploadOut | None:
    campaign = _campaign_or_404(db, campaign_id)
    try:
        upload = workflow.reanalyze(db, campaign, get_provider(get_settings()))
    except WorkflowError as error:
        raise _raise(error) from error
    return _upload_out(upload)


@router.post("/campaigns/{campaign_id}/submit", response_model=CampaignDetail)
def submit(campaign_id: int, staff: Developer, db: DbSession) -> CampaignDetail:
    campaign = _campaign_or_404(db, campaign_id)
    try:
        workflow.submit_for_approval(db, staff, campaign)
    except WorkflowError as error:
        raise _raise(error) from error
    return _detail(db, campaign)


@router.post("/campaigns/{campaign_id}/approve", response_model=CampaignDetail)
def approve(campaign_id: int, manager: Manager, db: DbSession) -> CampaignDetail:
    campaign = _campaign_or_404(db, campaign_id)
    try:
        workflow.approve(db, manager, campaign)
    except WorkflowError as error:
        raise _raise(error) from error
    return _detail(db, campaign)


@router.post("/campaigns/{campaign_id}/reject", response_model=CampaignDetail)
def reject(campaign_id: int, body: RejectIn, manager: Manager, db: DbSession) -> CampaignDetail:
    campaign = _campaign_or_404(db, campaign_id)
    try:
        workflow.reject(db, manager, campaign, body.note)
    except WorkflowError as error:
        raise _raise(error) from error
    return _detail(db, campaign)


@router.post("/campaigns/{campaign_id}/analysts", response_model=CampaignDetail, status_code=201)
def add_analyst(
    campaign_id: int, body: NewAnalystIn, staff: Developer, db: DbSession
) -> CampaignDetail:
    campaign = _campaign_or_404(db, campaign_id)
    try:
        workflow.add_analyst(db, campaign, body.username, body.password)
    except WorkflowError as error:
        raise _raise(error) from error
    return _detail(db, campaign)
