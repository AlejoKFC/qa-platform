"""Perfil y ranking de agentes. Todo parte de lo que dice la evaluación vigente de cada interacción:
el puntaje del analista si ya la revisó; si no, el propuesto por la IA."""

from dataclasses import dataclass, field

from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.ai.schemas import Criterion
from app.core.scope import scoped_select
from app.db.models import Agent, Evaluation, Interaction
from app.schemas.agent import (
    AgentProfile,
    AgentSummary,
    CriterionAverage,
    HistoryItem,
    RankingEntry,
    RankingOut,
)
from app.services.evaluation import active_rubric, parse_criteria

MIN_SAMPLE = 3  # con menos evaluaciones el promedio no es confiable: no entra al ranking
TOP_N = 5
STRENGTH_MIN = 80.0
IMPROVE_BELOW = 70.0
HISTORY_LIMIT = 20
PREVIEW_CHARS = 120


def is_reviewed(evaluation: Evaluation) -> bool:
    return evaluation.status in ("approved", "corrected")


def effective_total(evaluation: Evaluation) -> float | None:
    if is_reviewed(evaluation) and evaluation.final_total is not None:
        return evaluation.final_total
    return evaluation.ai_total


def effective_scores(evaluation: Evaluation) -> dict[str, int]:
    source = evaluation.ai_scores
    if is_reviewed(evaluation) and evaluation.final_scores is not None:
        source = evaluation.final_scores
    return {cid: item["score"] for cid, item in source.items() if item.get("applicable", True)}


@dataclass
class AgentData:
    agent: Agent
    interactions: list[Interaction] = field(default_factory=list)
    evaluations: dict[int, Evaluation] = field(default_factory=dict)  # por id de interacción

    @property
    def scored(self) -> list[float]:
        return [t for e in self.evaluations.values() if (t := effective_total(e)) is not None]

    @property
    def qa_avg(self) -> float | None:
        return round(sum(self.scored) / len(self.scored), 1) if self.scored else None


def _load(
    db: Session, campaign_id: int, agent_ids: list[int] | None = None
) -> dict[int, AgentData]:
    rubric = active_rubric(db, campaign_id)
    rubric_id = rubric.id if rubric else -1
    query = (
        scoped_select(Agent, campaign_id)
        .add_columns(Interaction, Evaluation)
        .outerjoin(
            Interaction,
            and_(Interaction.agent_id == Agent.id, Interaction.campaign_id == Agent.campaign_id),
        )
        .outerjoin(
            Evaluation,
            and_(
                Evaluation.interaction_id == Interaction.id,
                Evaluation.campaign_id == Interaction.campaign_id,
                Evaluation.rubric_id == rubric_id,
            ),
        )
    )
    if agent_ids is not None:
        query = query.where(Agent.id.in_(agent_ids))
    data: dict[int, AgentData] = {}
    for agent, interaction, evaluation in db.execute(query):
        item = data.setdefault(agent.id, AgentData(agent))
        if interaction is not None:
            item.interactions.append(interaction)
            if evaluation is not None:
                item.evaluations[interaction.id] = evaluation
    return data


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_agents(db: Session, campaign_id: int, search: str, limit: int) -> list[AgentSummary]:
    query = scoped_select(Agent, campaign_id).order_by(Agent.full_name).limit(limit)
    if search.strip():
        query = query.where(Agent.full_name.ilike(f"%{_escape_like(search.strip())}%", escape="\\"))
    agents = list(db.scalars(query))
    data = _load(db, campaign_id, [a.id for a in agents])
    return [
        AgentSummary(
            id=a.id,
            full_name=a.full_name,
            evaluated=len(data[a.id].evaluations) if a.id in data else 0,
            qa_avg=data[a.id].qa_avg if a.id in data else None,
        )
        for a in agents
    ]


def ranking(db: Session, campaign_id: int) -> RankingOut:
    qualified = [d for d in _load(db, campaign_id).values() if len(d.scored) >= MIN_SAMPLE]
    qualified.sort(key=lambda d: (-(d.qa_avg or 0), -len(d.scored), d.agent.full_name))
    entries = [
        RankingEntry(
            rank=position,
            agent_id=d.agent.id,
            full_name=d.agent.full_name,
            qa_avg=d.qa_avg or 0.0,
            evaluated=len(d.scored),
        )
        for position, d in enumerate(qualified[:TOP_N], start=1)
    ]
    return RankingOut(min_sample=MIN_SAMPLE, entries=entries)


def _criterion_averages(
    data: AgentData, criteria: list[Criterion]
) -> tuple[list[CriterionAverage], list[CriterionAverage]]:
    rows: list[CriterionAverage] = []
    for criterion in criteria:
        values = [
            scores[criterion.id]
            for e in data.evaluations.values()
            if criterion.id in (scores := effective_scores(e))
        ]
        if values:
            rows.append(
                CriterionAverage(
                    id=criterion.id,
                    description=criterion.description,
                    average=round(sum(values) / len(values), 1),
                    samples=len(values),
                )
            )
    strengths = sorted((r for r in rows if r.average >= STRENGTH_MIN), key=lambda r: -r.average)
    improvements = sorted((r for r in rows if r.average < IMPROVE_BELOW), key=lambda r: r.average)
    return strengths[:3], improvements[:3]


def agent_profile(db: Session, campaign_id: int, agent_id: int) -> AgentProfile | None:
    data = _load(db, campaign_id, [agent_id]).get(agent_id)
    if data is None:
        return None
    rubric = active_rubric(db, campaign_id)
    strengths, improvements = (
        _criterion_averages(data, parse_criteria(rubric)) if rubric else ([], [])
    )
    recent = sorted(data.interactions, key=lambda i: i.occurred_at, reverse=True)[:HISTORY_LIMIT]
    history = []
    for interaction in recent:
        evaluation = data.evaluations.get(interaction.id)
        history.append(
            HistoryItem(
                interaction_id=interaction.id,
                channel=interaction.channel,
                occurred_at=interaction.occurred_at,
                preview=interaction.content[:PREVIEW_CHARS],
                total=effective_total(evaluation) if evaluation else None,
                status=evaluation.status if evaluation else None,
                alert_count=len(evaluation.alerts) if evaluation else 0,
            )
        )
    return AgentProfile(
        id=data.agent.id,
        full_name=data.agent.full_name,
        interactions_total=len(data.interactions),
        evaluated=len(data.evaluations),
        reviewed=sum(is_reviewed(e) for e in data.evaluations.values()),
        qa_avg=data.qa_avg,
        alerts_total=sum(len(e.alerts) for e in data.evaluations.values()),
        small_sample=len(data.scored) < MIN_SAMPLE,
        min_sample=MIN_SAMPLE,
        strengths=strengths,
        improvements=improvements,
        history=history,
    )
