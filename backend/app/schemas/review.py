from typing import Literal

from pydantic import BaseModel, Field


class ReviewRequest(BaseModel):
    action: Literal["approve", "correct", "hold"]
    scores: dict[str, int] | None = None  # required when action = "correct"
    note: str | None = Field(default=None, max_length=1000)
    # Seconds the case was really on screen and in use, measured by the browser.
    active_seconds: int | None = Field(default=None, ge=0, le=24 * 3600)


class ReviewMetricsOut(BaseModel):
    evaluated: int
    reviewed: int
    approved_unchanged: int
    corrected: int
    on_hold: int
    concordance: float | None
    mean_abs_error_total: float | None
    avg_review_seconds: float | None
    baseline_seconds: int | None
    estimated_seconds_saved: int | None
    providers: list[str]
