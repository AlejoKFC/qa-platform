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
    has_high_alert: bool = False
    topic: str | None = None
    evaluated: bool = False


class InteractionPage(BaseModel):
    items: list[InteractionSummary]
    total: int  # matching interactions across all pages
    limit: int
    offset: int


class CriterionView(BaseModel):
    id: str
    name: str
    description: str
    source: str | None = None  # cita textual del documento de rúbrica de la empresa
    source_ref: str | None = None
    quotes: list[str] = []  # fragmentos textuales de la conversación que respaldan el puntaje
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
    rubric_source_filename: str | None = None
    review_seconds: int | None = None
    review_note: str | None = None
    analyzed_chars: int | None = None  # set when the AI only read the beginning and the end
    topic: str | None = None  # main contact reason, from the campaign's closed list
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
