from fastapi import APIRouter

from app.core.deps import CurrentUser
from app.schemas.campaign import CampaignOut, MeOut

router = APIRouter(tags=["me"])


@router.get("/me", response_model=MeOut)
def me(user: CurrentUser) -> MeOut:
    return MeOut(username=user.username, campaign=CampaignOut.model_validate(user.campaign))
