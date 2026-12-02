from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.ai.schemas import Criterion, CriterionResult
from app.ai.scoring import compute_total
from app.core.scope import scoped_select
from app.db.models import Campaign, Evaluation, User
from app.services.evaluation import active_rubric, evaluation_for, parse_criteria

REVIEW_TIME_CAP_SECONDS = 30 * 60  # descarta tiempos de pestañas abiertas y olvidadas
SCORE_TOLERANCE = 10  # el puntaje de IA y analista "concuerdan" si difieren en 10 puntos o menos


class ReviewError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _load(db: Session, campaign_id: int, interaction_id: int) -> tuple[Evaluation, list[Criterion]]:
    rubric = active_rubric(db, campaign_id)
    if rubric is None:
        raise ReviewError(404, "La campaña no tiene una rúbrica activa")
    evaluation = evaluation_for(db, campaign_id, interaction_id, rubric.id)
    if evaluation is None:
        raise ReviewError(404, "Esta interacción aún no tiene evaluación de la IA")
    return evaluation, parse_criteria(rubric)


def start_review(db: Session, user: User, interaction_id: int) -> None:
    """Marca el inicio de la revisión (idempotente). Es la base del tiempo de revisión."""
    evaluation, _ = _load(db, user.campaign_id, interaction_id)
    if evaluation.status == "pending" and evaluation.review_started_at is None:
        evaluation.review_started_at = datetime.now(UTC)
        db.commit()


def submit_review(
    db: Session,
    user: User,
    interaction_id: int,
    action: str,
    scores: dict[str, int] | None,
    note: str | None,
) -> Evaluation:
    evaluation, criteria = _load(db, user.campaign_id, interaction_id)
    if evaluation.status != "pending":
        raise ReviewError(409, "Esta evaluación ya fue revisada")
    ai: dict[str, Any] = evaluation.ai_scores
    applicable_ids = [c.id for c in criteria if ai.get(c.id, {}).get("applicable", True)]

    if action == "approve":
        if not ai:
            raise ReviewError(422, "La IA no generó puntaje: califica cada criterio manualmente")
        chosen = {cid: int(ai[cid]["score"]) for cid in applicable_ids}
    else:
        if set(scores or {}) != set(applicable_ids):
            raise ReviewError(
                422, f"Envía un puntaje para cada criterio aplicable: {applicable_ids}"
            )
        if any(not 0 <= value <= 100 for value in (scores or {}).values()):
            raise ReviewError(422, "Los puntajes deben estar entre 0 y 100")
        chosen = dict(scores or {})

    changed = (not ai) or any(chosen[cid] != int(ai[cid]["score"]) for cid in applicable_ids)
    final = {
        c.id: CriterionResult(
            score=chosen.get(c.id, 0), evidence="", applicable=c.id in applicable_ids
        )
        for c in criteria
    }
    now = datetime.now(UTC)
    evaluation.final_scores = {
        k: {"score": v.score, "applicable": v.applicable} for k, v in final.items()
    }
    evaluation.final_total = compute_total(criteria, final)
    evaluation.status = "corrected" if changed else "approved"
    evaluation.reviewed_by_id = user.id
    evaluation.reviewed_at = now
    evaluation.review_note = (note or "").strip()[:1000] or None
    if evaluation.review_started_at is not None:
        elapsed = int((now - evaluation.review_started_at).total_seconds())
        evaluation.review_seconds = min(elapsed, REVIEW_TIME_CAP_SECONDS)
    db.commit()
    return evaluation


@dataclass
class ReviewMetrics:
    evaluated: int
    reviewed: int
    approved_unchanged: int
    corrected: int
    concordance: float | None  # % de criterios donde IA y analista difieren <= tolerancia
    mean_abs_error_total: float | None
    avg_review_seconds: float | None
    baseline_seconds: int | None
    estimated_seconds_saved: int | None
    providers: list[str]


def review_metrics(db: Session, campaign: Campaign) -> ReviewMetrics:
    rows = list(db.scalars(scoped_select(Evaluation, campaign.id)))
    reviewed = [e for e in rows if e.status in ("approved", "corrected")]
    pairs = agree = 0
    errors: list[float] = []
    for e in reviewed:
        if not e.ai_scores or e.final_scores is None:
            continue  # la IA no puntuó: no hay con qué comparar
        for cid, ai_item in e.ai_scores.items():
            final_item = e.final_scores.get(cid)
            if final_item and ai_item.get("applicable", True) and final_item["applicable"]:
                pairs += 1
                agree += abs(ai_item["score"] - final_item["score"]) <= SCORE_TOLERANCE
        if e.ai_total is not None and e.final_total is not None:
            errors.append(abs(e.ai_total - e.final_total))
    times = [e.review_seconds for e in reviewed if e.review_seconds is not None]
    avg = sum(times) / len(times) if times else None
    baseline = campaign.settings.get("manual_review_seconds")
    saved = round((baseline - avg) * len(times)) if baseline and avg is not None else None
    return ReviewMetrics(
        evaluated=len(rows),
        reviewed=len(reviewed),
        approved_unchanged=sum(e.status == "approved" for e in reviewed),
        corrected=sum(e.status == "corrected" for e in reviewed),
        concordance=round(100 * agree / pairs, 1) if pairs else None,
        mean_abs_error_total=round(sum(errors) / len(errors), 1) if errors else None,
        avg_review_seconds=round(avg, 1) if avg is not None else None,
        baseline_seconds=baseline,
        estimated_seconds_saved=saved,
        providers=sorted({e.provider for e in rows}),
    )
