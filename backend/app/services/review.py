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
OPEN_STATUSES = ("pending", "on_hold")  # estados en los que el analista todavía puede decidir
SCORE_TOLERANCE = 10  # el puntaje de IA y analista "concuerdan" si difieren en 10 puntos o menos


class ReviewError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _load(db: Session, campaign_id: int, interaction_id: int) -> tuple[Evaluation, list[Criterion]]:
    """Loads the evaluation LOCKED (SELECT ... FOR UPDATE) until the caller commits."""
    rubric = active_rubric(db, campaign_id)
    if rubric is None:
        raise ReviewError(404, "This campaign has no active rubric")
    evaluation = evaluation_for(db, campaign_id, interaction_id, rubric.id, for_update=True)
    if evaluation is None:
        raise ReviewError(404, "This interaction has no AI analysis yet")
    return evaluation, parse_criteria(rubric)


def _segment_seconds(evaluation: Evaluation, now: datetime, active_seconds: int | None) -> int:
    """Seconds of review to add for this decision.

    The browser reports how long the case was really on screen and in use (`active_seconds`:
    visible tab, analyst not idle). The server never accepts more than the wall-clock time since
    the case was first opened, nor more than the cap. Without a browser report (old clients, CLI)
    it falls back to the wall-clock time, capped.
    """
    if evaluation.review_started_at is None:
        return 0
    elapsed = max(int((now - evaluation.review_started_at).total_seconds()), 0)
    seconds = elapsed if active_seconds is None else min(active_seconds, elapsed)
    return min(seconds, REVIEW_TIME_CAP_SECONDS)


def start_review(db: Session, user: User, interaction_id: int) -> None:
    """Marca el inicio de una sesión de revisión (idempotente)."""
    evaluation, _ = _load(db, user.campaign_id, interaction_id)
    if evaluation.status in OPEN_STATUSES and evaluation.review_started_at is None:
        evaluation.review_started_at = datetime.now(UTC)
        db.commit()


def submit_review(
    db: Session,
    user: User,
    interaction_id: int,
    action: str,
    scores: dict[str, int] | None,
    note: str | None,
    active_seconds: int | None = None,
) -> Evaluation:
    evaluation, criteria = _load(db, user.campaign_id, interaction_id)
    if evaluation.status not in OPEN_STATUSES:
        db.rollback()  # releases the row lock
        raise ReviewError(409, "This analysis was already reviewed by someone else")
    clean_note = (note or "").strip()[:1000] or None
    now = datetime.now(UTC)

    if action == "hold":
        if not clean_note:
            raise ReviewError(422, "Add a note explaining why this analysis stays in review")
        evaluation.review_seconds = (evaluation.review_seconds or 0) + _segment_seconds(
            evaluation, now, active_seconds
        )
        evaluation.review_started_at = None  # el tiempo en espera no cuenta como revisión
        evaluation.status = "on_hold"
        evaluation.review_note = clean_note
        db.commit()
        return evaluation

    ai: dict[str, Any] = evaluation.ai_scores
    applicable_ids = [c.id for c in criteria if ai.get(c.id, {}).get("applicable", True)]
    if action == "approve":
        if not ai:
            raise ReviewError(422, "The AI gave no scores: score each criterion manually")
        chosen = {cid: int(ai[cid]["score"]) for cid in applicable_ids}
    else:
        if set(scores or {}) != set(applicable_ids):
            raise ReviewError(422, f"Send a score for every applicable criterion: {applicable_ids}")
        if any(not 0 <= value <= 100 for value in (scores or {}).values()):
            raise ReviewError(422, "Scores must be between 0 and 100")
        chosen = dict(scores or {})

    changed = (not ai) or any(chosen[cid] != int(ai[cid]["score"]) for cid in applicable_ids)
    final = {
        c.id: CriterionResult(
            score=chosen.get(c.id, 0), evidence="", applicable=c.id in applicable_ids
        )
        for c in criteria
    }
    evaluation.final_scores = {
        k: {"score": v.score, "applicable": v.applicable} for k, v in final.items()
    }
    evaluation.final_total = compute_total(criteria, final)
    evaluation.status = "corrected" if changed else "approved"
    evaluation.reviewed_by_id = user.id
    evaluation.reviewed_at = now
    evaluation.review_note = clean_note
    if evaluation.review_started_at is not None or evaluation.review_seconds is not None:
        evaluation.review_seconds = (evaluation.review_seconds or 0) + _segment_seconds(
            evaluation, now, active_seconds
        )
    evaluation.review_started_at = None
    db.commit()
    return evaluation


@dataclass
class ReviewMetrics:
    evaluated: int
    reviewed: int
    approved_unchanged: int
    corrected: int
    on_hold: int
    concordance: float | None  # % de criterios donde IA y analista difieren <= tolerancia
    mean_abs_error_total: float | None
    avg_review_seconds: float | None
    baseline_seconds: int | None
    estimated_seconds_saved: int | None
    providers: list[str]


def criterion_agreement(reviewed: list[Evaluation]) -> float | None:
    """THE definition of AI–analyst agreement, used everywhere (Home and daily report):
    % of applicable criteria where the AI and the analyst scores differ by <= SCORE_TOLERANCE."""
    pairs = agree = 0
    for e in reviewed:
        if not e.ai_scores or e.final_scores is None:
            continue  # la IA no puntuó: no hay con qué comparar
        for cid, ai_item in e.ai_scores.items():
            final_item = e.final_scores.get(cid)
            if final_item and ai_item.get("applicable", True) and final_item["applicable"]:
                pairs += 1
                agree += abs(ai_item["score"] - final_item["score"]) <= SCORE_TOLERANCE
    return round(100 * agree / pairs, 1) if pairs else None


def review_metrics(db: Session, campaign: Campaign) -> ReviewMetrics:
    rows = list(db.scalars(scoped_select(Evaluation, campaign.id)))
    reviewed = [e for e in rows if e.status in ("approved", "corrected")]
    errors = [
        abs(e.ai_total - e.final_total)
        for e in reviewed
        if e.ai_total is not None and e.final_total is not None
    ]
    times = [e.review_seconds for e in reviewed if e.review_seconds is not None]
    avg = sum(times) / len(times) if times else None
    baseline = campaign.settings.get("manual_review_seconds")
    saved = round((baseline - avg) * len(times)) if baseline and avg is not None else None
    return ReviewMetrics(
        evaluated=len(rows),
        reviewed=len(reviewed),
        approved_unchanged=sum(e.status == "approved" for e in reviewed),
        corrected=sum(e.status == "corrected" for e in reviewed),
        on_hold=sum(e.status == "on_hold" for e in rows),
        concordance=criterion_agreement(reviewed),
        mean_abs_error_total=round(sum(errors) / len(errors), 1) if errors else None,
        avg_review_seconds=round(avg, 1) if avg is not None else None,
        baseline_seconds=baseline,
        estimated_seconds_saved=saved,
        providers=sorted({e.provider for e in rows}),
    )
