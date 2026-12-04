from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.evaluator import EvaluationError, evaluate, validate_output
from app.ai.providers.base import LLMProvider
from app.ai.schemas import Criterion
from app.ai.scoring import compute_total, critical_alerts
from app.ai.topics import campaign_topics, normalize_topic
from app.core.config import get_settings
from app.core.scope import scoped_select
from app.db.models import Campaign, Evaluation, Interaction, Rubric


@dataclass
class RunSummary:
    evaluated: int = 0
    marked_for_human: int = 0  # la IA no dio salida válida: queda para revisión manual
    postponed: int = 0  # falla transitoria del proveedor: se reintenta en la próxima corrida
    note: str = ""


def active_rubric(db: Session, campaign_id: int) -> Rubric | None:
    return db.scalar(
        scoped_select(Rubric, campaign_id)
        .where(Rubric.status == "active")
        .order_by(Rubric.version.desc())
    )


def parse_criteria(rubric: Rubric) -> list[Criterion]:
    return [Criterion.model_validate(item) for item in rubric.criteria]


def evaluate_pending(
    db: Session, campaign: Campaign, provider: LLMProvider, limit: int
) -> RunSummary:
    """Evalúa interacciones de UNA campaña que aún no tienen evaluación con la rúbrica activa."""
    summary = RunSummary()
    rubric = active_rubric(db, campaign.id)
    if rubric is None:
        summary.note = "la campaña no tiene una rúbrica activa"
        return summary
    try:
        criteria = parse_criteria(rubric)
    except ValidationError as error:
        summary.note = f"la rúbrica activa no es válida: {error.error_count()} error(es)"
        return summary

    settings = get_settings()
    topics = campaign_topics(campaign.settings)
    cap = min(limit, settings.ai_max_evals_per_run)  # tope de costo por corrida
    done = scoped_select(Evaluation, campaign.id).with_only_columns(Evaluation.interaction_id)
    pending = (
        scoped_select(Interaction, campaign.id)
        .where(Interaction.id.not_in(done.where(Evaluation.rubric_id == rubric.id)))
        .order_by(Interaction.occurred_at.desc())
        .limit(cap)
    )
    for interaction in db.scalars(pending).all():
        try:
            result = evaluate(
                provider,
                criteria,
                interaction.channel,
                interaction.content,
                settings.ai_max_chars,
                settings.ai_max_output_tokens,
                topics,
            )
        except EvaluationError as error:
            if error.transient:
                summary.postponed += 1
                continue
            failed = _failed_evaluation(campaign.id, interaction.id, rubric.id, str(error))
            failed.provider = provider.name
            db.add(failed)
            summary.marked_for_human += 1
            continue
        db.add(
            Evaluation(
                campaign_id=campaign.id,
                interaction_id=interaction.id,
                rubric_id=rubric.id,
                ai_scores={k: v.model_dump() for k, v in result.scores.items()},
                ai_total=result.total,
                alerts=[a.model_dump() for a in result.alerts],
                status="pending",
                provider=provider.name,
                analyzed_chars=result.analyzed_chars,
                topic=result.topic,
            )
        )
        summary.evaluated += 1
    db.commit()
    return summary


def _failed_evaluation(
    campaign_id: int, interaction_id: int, rubric_id: int, reason: str
) -> Evaluation:
    return Evaluation(
        campaign_id=campaign_id,
        interaction_id=interaction_id,
        rubric_id=rubric_id,
        ai_scores={},
        ai_total=None,
        alerts=[{"type": "evaluation_failed", "severity": "high", "evidence": reason[:300]}],
        status="pending",
    )


def evaluation_for(
    db: Session, campaign_id: int, interaction_id: int, rubric_id: int, for_update: bool = False
) -> Evaluation | None:
    """`for_update` locks the row until commit: two reviews of the same case run one after the
    other, so the second one sees the first decision instead of overwriting it."""
    query = scoped_select(Evaluation, campaign_id).where(
        Evaluation.interaction_id == interaction_id, Evaluation.rubric_id == rubric_id
    )
    if for_update:
        query = query.with_for_update()
    return db.scalar(query)


def rubric_by_id(db: Session, campaign_id: int, rubric_id: int) -> Rubric | None:
    return db.scalar(
        select(Rubric).where(Rubric.id == rubric_id, Rubric.campaign_id == campaign_id)
    )


@dataclass
class ImportSummary:
    imported: int = 0
    skipped_existing: int = 0
    errors: list[str] = field(default_factory=list)


def import_evaluations(
    db: Session, campaign: Campaign, payload: dict[str, Any], provider_label: str
) -> ImportSummary:
    """Carga evaluaciones hechas fuera de la app (p. ej. por Claude en un chat).

    Pasan por las MISMAS validaciones y el MISMO cálculo que las del modelo: el total y las
    alertas críticas los calcula el código, y las evaluaciones nacen "pendientes de revisión".
    """
    summary = ImportSummary()
    rubric = active_rubric(db, campaign.id)
    if rubric is None:
        summary.errors.append("la campaña no tiene una rúbrica activa")
        return summary
    if payload.get("rubric_version") != rubric.version:
        summary.errors.append(
            f"el archivo es para la rúbrica v{payload.get('rubric_version')}, "
            f"la activa es v{rubric.version}"
        )
        return summary
    criteria = parse_criteria(rubric)
    for entry in payload.get("evaluations", []):
        external_id = str(entry.get("external_id", ""))
        interaction = db.scalar(
            scoped_select(Interaction, campaign.id).where(Interaction.external_id == external_id)
        )
        if interaction is None:
            summary.errors.append(f"{external_id}: no existe en la campaña {campaign.slug}")
            continue
        if evaluation_for(db, campaign.id, interaction.id, rubric.id) is not None:
            summary.skipped_existing += 1
            continue
        try:
            output = validate_output(
                {
                    "criteria": entry.get("criteria"),
                    "alerts": entry.get("alerts", []),
                    "topic": entry.get("topic"),
                },
                criteria,
                interaction.content,
            )
        except ValueError as error:
            summary.errors.append(f"{external_id}: {str(error)[:150]}")
            continue
        db.add(
            Evaluation(
                campaign_id=campaign.id,
                interaction_id=interaction.id,
                rubric_id=rubric.id,
                ai_scores={k: v.model_dump() for k, v in output.criteria.items()},
                ai_total=compute_total(criteria, output.criteria),
                alerts=[
                    a.model_dump()
                    for a in [*output.alerts, *critical_alerts(criteria, output.criteria)]
                ],
                status="pending",
                provider=provider_label,
                topic=normalize_topic(output.topic, campaign_topics(campaign.settings)),
            )
        )
        summary.imported += 1
    db.commit()
    return summary
