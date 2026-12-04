from typing import Annotated, Literal

from pydantic import BaseModel, Field

Score = Annotated[int, Field(ge=0, le=100)]
CRITICAL_FAIL_BELOW = 50  # un criterio crítico con menos de esto dispara alerta alta


class Criterion(BaseModel):
    """Un criterio de la rúbrica de una campaña (se guarda como JSONB)."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")
    name: str = Field(default="", max_length=120)  # título legible; si falta se usa el id
    weight: float = Field(gt=0)
    critical: bool = False
    description: str = Field(min_length=3, max_length=500)
    # Cita textual del documento de la empresa de donde sale el criterio, y dónde está.
    source: str | None = Field(default=None, max_length=600)
    source_ref: str | None = Field(default=None, max_length=60)


class CriterionResult(BaseModel):
    score: Score
    evidence: str = Field(max_length=500)  # el "por qué" del puntaje
    # Fragmentos TEXTUALES de la conversación que respaldan el puntaje (se verifican en código).
    quotes: list[str] = Field(default_factory=list, max_length=3)
    applicable: bool = (
        True  # False = el criterio no aplica a esta conversación (no pesa en el total)
    )


class Alert(BaseModel):
    type: str = Field(max_length=40)
    severity: Literal["low", "medium", "high"]
    evidence: str = Field(max_length=500)


class ModelOutput(BaseModel):
    """Lo único que se acepta del modelo: JSON con esta forma exacta."""

    criteria: dict[str, CriterionResult]
    alerts: list[Alert] = []
    topic: str | None = Field(default=None, max_length=120)  # main contact reason


class EvaluationResult(BaseModel):
    scores: dict[str, CriterionResult]
    alerts: list[Alert]
    total: float | None
    analyzed_chars: int | None = None  # None = the whole conversation was sent to the model
    topic: str | None = None  # one of the campaign's topics (None if not classified)
