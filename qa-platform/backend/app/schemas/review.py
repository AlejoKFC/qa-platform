from typing import Literal

from pydantic import BaseModel, Field


class ReviewRequest(BaseModel):
    action: Literal["approve", "correct"]
    scores: dict[str, int] | None = None  # obligatorio si action = "correct"
    note: str | None = Field(default=None, max_length=1000)


class ReviewMetricsOut(BaseModel):
    evaluated: int
    reviewed: int
    approved_unchanged: int
    corrected: int
    concordance: float | None
    mean_abs_error_total: float | None
    avg_review_seconds: float | None
    baseline_seconds: int | None
    estimated_seconds_saved: int | None
    providers: list[str]
