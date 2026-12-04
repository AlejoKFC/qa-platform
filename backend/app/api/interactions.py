from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import ColumnElement, Select, and_, case, func, select

from app.core.deps import CurrentUser, DbSession
from app.core.scope import scoped_select
from app.db.models import Agent, Evaluation, Interaction, Rubric
from app.schemas.interaction import (
    CriterionView,
    EvaluationOut,
    InteractionDetail,
    InteractionPage,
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


OPEN_STATUSES = ("pending", "on_hold")
REVIEWED_STATUSES = ("approved", "corrected")


def _has_high_alert() -> ColumnElement[bool]:
    # JSONB containment (@>): at least one alert with severity "high".
    return Evaluation.alerts.contains([{"severity": "high"}])


def _score() -> ColumnElement[float]:
    """The analyst's score when reviewed, otherwise the AI's (same rule as effective_total)."""
    return func.coalesce(Evaluation.final_total, Evaluation.ai_total)


@router.get("", response_model=InteractionPage)
def list_interactions(
    user: CurrentUser,
    db: DbSession,
    channel: Annotated[Literal["chat", "ticket"] | None, Query()] = None,
    agent_id: Annotated[int | None, Query()] = None,
    view: Annotated[Literal["all", "queue"], Query()] = "all",
    status: Annotated[
        Literal["open", "pending", "on_hold", "reviewed", "not_analyzed"] | None, Query()
    ] = None,
    alerts: Annotated[Literal["any", "high"] | None, Query()] = None,
    score_below: Annotated[int | None, Query(ge=1, le=100)] = None,
    topic: Annotated[str | None, Query(max_length=60)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InteractionPage:
    """List of interactions.

    view=queue is the review queue: only analyses still waiting for a decision, high-severity
    alerts first, then the lowest scores, then the oldest. view=all is the history, newest first.
    """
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
    if view == "queue":
        query = query.where(Evaluation.status.in_(OPEN_STATUSES))
    query = _filter_status(query, status)
    if alerts == "any":
        query = query.where(func.jsonb_array_length(Evaluation.alerts) > 0)
    elif alerts == "high":
        query = query.where(_has_high_alert())
    if score_below is not None:
        query = query.where(_score() < score_below)
    if topic is not None:
        query = query.where(Evaluation.topic == topic)

    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    order: tuple[ColumnElement[Any], ...]
    if view == "queue":
        order = (
            case((_has_high_alert(), 0), else_=1),
            _score().asc().nulls_first(),  # failed analyses (no score) need a human first
            Interaction.occurred_at.asc(),
            Interaction.id.asc(),
        )
    else:
        order = (Interaction.occurred_at.desc(), Interaction.id.desc())
    rows = db.execute(query.order_by(*order).limit(limit).offset(offset))
    return InteractionPage(
        items=[
            _summary(interaction, agent_name, evaluation)
            for interaction, agent_name, evaluation in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def _filter_status(query: Select[Any], status: str | None) -> Select[Any]:
    if status == "open":
        return query.where(Evaluation.status.in_(OPEN_STATUSES))
    if status == "reviewed":
        return query.where(Evaluation.status.in_(REVIEWED_STATUSES))
    if status == "not_analyzed":
        return query.where(Evaluation.id.is_(None))
    if status is not None:
        return query.where(Evaluation.status == status)
    return query


def _summary(
    interaction: Interaction, agent_name: str, evaluation: Evaluation | None
) -> InteractionSummary:
    return InteractionSummary(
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
        topic=evaluation.topic if evaluation else None,
        has_high_alert=evaluation is not None
        and any(a.get("severity") == "high" for a in evaluation.alerts),
        evaluated=evaluation is not None,
    )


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
        topic=evaluation.topic,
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
