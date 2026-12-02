from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class InteractionSummary(BaseModel):
    id: int
    channel: str
    agent_id: int
    agent_name: str
    occurred_at: datetime
    preview: str
    ai_total: float | None = None
    total: float | None = None  # el del analista si ya revisó; si no, el de la IA
    status: str | None = None
    alert_count: int = 0
    evaluated: bool = False


class CriterionView(BaseModel):
    id: str
    description: str
    weight: float
    critical: bool
    score: int | None
    evidence: str
    applicable: bool = True
    final_score: int | None = None


class EvaluationOut(BaseModel):
    status: str
    ai_total: float | None
    final_total: float | None = None
    rubric_version: int
    provider: str
    review_seconds: int | None = None
    review_note: str | None = None
    criteria: list[CriterionView]
    alerts: list[dict[str, Any]]


class InteractionDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel: str
    agent_id: int
    agent_name: str
    occurred_at: datetime
    content: str
    evaluation: EvaluationOut | None = None
