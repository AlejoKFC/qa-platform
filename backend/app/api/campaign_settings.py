"""Per-campaign settings managed from the staff portal: contact topics and Slack alerts."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from app.ai.topics import campaign_topics, clean_topics
from app.alerts import slack
from app.core.deps import CurrentStaff, DbSession
from app.db.models import Campaign

router = APIRouter(prefix="/staff/campaigns/{campaign_id}", tags=["campaign settings"])


def get_slack_sender() -> slack.SlackSender:
    """Overridden in tests with a fake sender."""
    return slack.HttpSlackSender()


SlackSenderDep = Annotated[slack.SlackSender, Depends(get_slack_sender)]


def _campaign(db: DbSession, campaign_id: int) -> Campaign:
    campaign = db.get(Campaign, campaign_id)
    if campaign is None:
        raise HTTPException(404, "Campaign not found")
    return campaign


# ---------------------------------------------------------------- topics


class TopicsIn(BaseModel):
    topics: list[str] = Field(max_length=50)


class TopicsOut(BaseModel):
    topics: list[str]  # includes "Other" at the end
    custom: bool  # False = the default list


@router.get("/topics", response_model=TopicsOut)
def get_topics(campaign_id: int, staff: CurrentStaff, db: DbSession) -> TopicsOut:
    campaign = _campaign(db, campaign_id)
    return TopicsOut(
        topics=campaign_topics(campaign.settings), custom="topics" in campaign.settings
    )


@router.put("/topics", response_model=TopicsOut)
def set_topics(campaign_id: int, body: TopicsIn, staff: CurrentStaff, db: DbSession) -> TopicsOut:
    campaign = _campaign(db, campaign_id)
    try:
        topics = clean_topics(body.topics)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    campaign.settings = {**campaign.settings, "topics": topics}
    db.commit()
    # Only new analyses use the new list; past ones keep the topic they were given.
    return TopicsOut(topics=campaign_topics(campaign.settings), custom=True)


# ---------------------------------------------------------------- Slack


class SlackIn(BaseModel):
    webhook_url: str = Field(max_length=slack.MAX_WEBHOOK_LENGTH)


class SlackOut(BaseModel):
    configured: bool
    hint: str | None
    connected_at: str | None
    last_sent_at: str | None
    last_error: str | None


def _slack_out(campaign: Campaign) -> SlackOut:
    return SlackOut(**vars(slack.status(campaign)))


@router.get("/slack", response_model=SlackOut)
def get_slack(campaign_id: int, staff: CurrentStaff, db: DbSession) -> SlackOut:
    return _slack_out(_campaign(db, campaign_id))


@router.put("/slack", response_model=SlackOut)
def connect_slack(campaign_id: int, body: SlackIn, staff: CurrentStaff, db: DbSession) -> SlackOut:
    campaign = _campaign(db, campaign_id)
    try:
        slack.connect(db, campaign, body.webhook_url, staff, datetime.now(UTC))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return _slack_out(campaign)


@router.delete("/slack", status_code=status.HTTP_204_NO_CONTENT)
def disconnect_slack(campaign_id: int, staff: CurrentStaff, db: DbSession) -> Response:
    slack.disconnect(db, _campaign(db, campaign_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/slack/test", status_code=status.HTTP_204_NO_CONTENT)
def test_slack(
    campaign_id: int, staff: CurrentStaff, db: DbSession, sender: SlackSenderDep
) -> Response:
    try:
        slack.send_test(_campaign(db, campaign_id), sender)
    except slack.AlertError as error:
        raise HTTPException(502, str(error)) from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)
