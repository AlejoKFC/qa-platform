from typing import Any

from pydantic import BaseModel, ConfigDict


class CampaignOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    name: str
    branding: dict[str, Any]
    channels: list[str] = []


class MeOut(BaseModel):
    username: str
    campaign: CampaignOut
