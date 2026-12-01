from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import and_

from app.core.deps import CurrentUser, DbSession
from app.core.scope import scoped_select
from app.db.models import Evaluation, Interaction, Rubric
from app.schemas.interaction import (
    CriterionView,
    EvaluationOut,
    InteractionDetail,
    InteractionSummary,
)
from app.services.evaluation import active_rubric, evaluation_for, rubric_by_id

router = APIRouter(prefix="/interactions", tags=["interactions"])
PREVIEW_CHARS = 140


@router.get("", response_model=list[InteractionSummary])
def list_interactions(
    user: CurrentUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[InteractionSummary]:
    rubric = active_rubric(db, user.campaign_id)
    rubric_id = rubric.id if rubric else -1
    query = (
        scoped_select(Interaction, user.campaign_id)
        .add_columns(Evaluation)
        .outerjoin(
            Evaluation,
            and_(
                Evaluation.interaction_id == Interaction.id,
                Evaluation.campaign_id == Interaction.campaign_id,
                Evaluation.rubric_id == rubric_id,
            ),
        )
        .order_by(Interaction.occurred_at.desc(), Interaction.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [
        InteractionSummary(
            id=interaction.id,
            channel=interaction.channel,
            agent_name=interaction.agent_name,
            occurred_at=interaction.occurred_at,
            preview=interaction.content[:PREVIEW_CHARS],
            ai_total=evaluation.ai_total if evaluation else None,
            alert_count=len(evaluation.alerts) if evaluation else 0,
            evaluated=evaluation is not None,
        )
        for interaction, evaluation in db.execute(query)
    ]


def _evaluation_view(evaluation: Evaluation, rubric: Rubric) -> EvaluationOut:
    criteria = [
        CriterionView(
            id=item["id"],
            description=item["description"],
            weight=item["weight"],
            critical=item.get("critical", False),
            score=evaluation.ai_scores.get(item["id"], {}).get("score"),
            evidence=evaluation.ai_scores.get(item["id"], {}).get("evidence", ""),
        )
        for item in rubric.criteria
    ]
    return EvaluationOut(
        status=evaluation.status,
        ai_total=evaluation.ai_total,
        rubric_version=rubric.version,
        criteria=criteria,
        alerts=evaluation.alerts,
    )


@router.get("/{interaction_id}", response_model=InteractionDetail)
def get_interaction(interaction_id: int, user: CurrentUser, db: DbSession) -> InteractionDetail:
    interaction = db.scalar(
        scoped_select(Interaction, user.campaign_id).where(Interaction.id == interaction_id)
    )
    if interaction is None:
        # 404 y no 403: no confirma que el recurso existe en otra campaña.
        raise HTTPException(404, "Interacción no encontrada")
    detail = InteractionDetail.model_validate(interaction)
    rubric = active_rubric(db, user.campaign_id)
    if rubric is not None:
        evaluation = evaluation_for(db, user.campaign_id, interaction.id, rubric.id)
        stored_rubric = rubric_by_id(db, user.campaign_id, rubric.id)
        if evaluation is not None and stored_rubric is not None:
            detail.evaluation = _evaluation_view(evaluation, stored_rubric)
    return detail
