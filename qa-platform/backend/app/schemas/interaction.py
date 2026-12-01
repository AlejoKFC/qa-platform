from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class InteractionSummary(BaseModel):
    id: int
    channel: str
    agent_name: str
    occurred_at: datetime
    preview: str
    ai_total: float | None = None
    alert_count: int = 0
    evaluated: bool = False


class CriterionView(BaseModel):
    id: str
    description: str
    weight: float
    critical: bool
    score: int | None
    evidence: str


class EvaluationOut(BaseModel):
    status: str
    ai_total: float | None
    rubric_version: int
    criteria: list[CriterionView]
    alerts: list[dict[str, Any]]


class InteractionDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel: str
    agent_name: str
    occurred_at: datetime
    content: str
    evaluation: EvaluationOut | None = None
