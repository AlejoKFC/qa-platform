from datetime import datetime

from pydantic import BaseModel


class AgentSummary(BaseModel):
    id: int
    full_name: str
    evaluated: int
    qa_avg: float | None


class RankingEntry(BaseModel):
    rank: int
    agent_id: int
    full_name: str
    qa_avg: float
    evaluated: int


class RankingOut(BaseModel):
    min_sample: int
    entries: list[RankingEntry]  # solo los mejores; el resto no se expone


class CriterionAverage(BaseModel):
    id: str
    description: str
    average: float
    samples: int


class HistoryItem(BaseModel):
    interaction_id: int
    channel: str
    occurred_at: datetime
    preview: str
    total: float | None
    status: str | None
    alert_count: int


class AgentProfile(BaseModel):
    id: int
    full_name: str
    interactions_total: int
    evaluated: int
    reviewed: int
    qa_avg: float | None
    alerts_total: int
    small_sample: bool
    min_sample: int
    strengths: list[CriterionAverage]
    improvements: list[CriterionAverage]
    history: list[HistoryItem]
