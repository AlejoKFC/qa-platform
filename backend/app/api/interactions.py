from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import Select, and_

from app.core.deps import CurrentUser, DbSession
from app.core.scope import scoped_select
from app.db.models import Agent, Evaluation, Interaction, Rubric
from app.schemas.interaction import (
    CriterionView,
    EvaluationOut,
    InteractionDetail,
    InteractionSummary,
)
from app.services.agents import effective_total
from app.services.evaluation import active_rubric, evaluation_for, rubric_by_id

router = APIRouter(prefix="/interactions", tags=["interactions"])
PREVIEW_CHARS = 140


def _with_agent(query: Select[Any]) -> Select[Any]:
    """Agrega el nombre completo del agente; la unión incluye la campaña, no solo el id."""
    return query.add_columns(Agent.full_name).join(
        Agent, and_(Agent.id == Interaction.agent_id, Agent.campaign_id == Interaction.campaign_id)
    )


@router.get("", response_model=list[InteractionSummary])
def list_interactions(
    user: CurrentUser,
    db: DbSession,
    channel: Annotated[Literal["chat", "ticket"] | None, Query()] = None,
    agent_id: Annotated[int | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[InteractionSummary]:
    rubric = active_rubric(db, user.campaign_id)
    rubric_id = rubric.id if rubric else -1
    query = _with_agent(scoped_select(Interaction, user.campaign_id))
    query = query.add_columns(Evaluation).outerjoin(
        Evaluation,
        and_(
            Evaluation.interaction_id == Interaction.id,
            Evaluation.campaign_id == Interaction.campaign_id,
            Evaluation.rubric_id == rubric_id,
        ),
    )
    if channel is not None:
        query = query.where(Interaction.channel == channel)
    if agent_id is not None:
        query = query.where(Interaction.agent_id == agent_id)
    query = (
        query.order_by(Interaction.occurred_at.desc(), Interaction.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [
        InteractionSummary(
            id=interaction.id,
            channel=interaction.channel,
            agent_id=interaction.agent_id,
            agent_name=agent_name,
            occurred_at=interaction.occurred_at,
            preview=interaction.content[:PREVIEW_CHARS],
            ai_total=evaluation.ai_total if evaluation else None,
            total=effective_total(evaluation) if evaluation else None,
            status=evaluation.status if evaluation else None,
            alert_count=len(evaluation.alerts) if evaluation else 0,
            evaluated=evaluation is not None,
        )
        for interaction, agent_name, evaluation in db.execute(query)
    ]


def evaluation_view(evaluation: Evaluation, rubric: Rubric) -> EvaluationOut:
    criteria = [
        CriterionView(
            id=item["id"],
            name=item.get("name") or item["id"].replace("_", " ").capitalize(),
            description=item["description"],
            source=item.get("source"),
            source_ref=item.get("source_ref"),
            quotes=evaluation.ai_scores.get(item["id"], {}).get("quotes", []),
            weight=item["weight"],
            critical=item.get("critical", False),
            score=evaluation.ai_scores.get(item["id"], {}).get("score"),
            evidence=evaluation.ai_scores.get(item["id"], {}).get("evidence", ""),
            applicable=evaluation.ai_scores.get(item["id"], {}).get("applicable", True),
            final_score=(evaluation.final_scores or {}).get(item["id"], {}).get("score"),
        )
        for item in rubric.criteria
    ]
    return EvaluationOut(
        status=evaluation.status,
        ai_total=evaluation.ai_total,
        final_total=evaluation.final_total,
        rubric_version=rubric.version,
        provider=evaluation.provider,
        rubric_source_filename=rubric.source_filename,
        review_seconds=evaluation.review_seconds,
        review_note=evaluation.review_note,
        analyzed_chars=evaluation.analyzed_chars,
        criteria=criteria,
        alerts=evaluation.alerts,
    )


@router.get("/{interaction_id}", response_model=InteractionDetail)
def get_interaction(interaction_id: int, user: CurrentUser, db: DbSession) -> InteractionDetail:
    row = db.execute(
        _with_agent(scoped_select(Interaction, user.campaign_id)).where(
            Interaction.id == interaction_id
        )
    ).first()
    if row is None:
        # 404 y no 403: no confirma que el recurso existe en otra campaña.
        raise HTTPException(404, "Interaction not found")
    interaction, agent_name = row
    detail = InteractionDetail(
        id=interaction.id,
        channel=interaction.channel,
        agent_id=interaction.agent_id,
        agent_name=agent_name,
        occurred_at=interaction.occurred_at,
        content=interaction.content,
    )
    rubric = active_rubric(db, user.campaign_id)
    if rubric is not None:
        evaluation = evaluation_for(db, user.campaign_id, interaction.id, rubric.id)
        stored_rubric = rubric_by_id(db, user.campaign_id, rubric.id)
        if evaluation is not None and stored_rubric is not None:
            detail.evaluation = evaluation_view(evaluation, stored_rubric)
    return detail
