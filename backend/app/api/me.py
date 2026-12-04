from fastapi import APIRouter

from app.core.deps import CurrentUser
from app.schemas.campaign import CampaignOut, MeOut
from app.services.admin import enabled_channels

router = APIRouter(tags=["me"])


@router.get("/me", response_model=MeOut)
def me(user: CurrentUser) -> MeOut:
    campaign = CampaignOut.model_validate(user.campaign)
    campaign.channels = enabled_channels(user.campaign)
    return MeOut(username=user.username, campaign=campaign)
