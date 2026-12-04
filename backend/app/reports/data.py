"""Builds the numbers of a campaign's daily report.

"Yesterday" is a calendar day in REPORT_TIMEZONE. Every query goes through scoped_select, so a
report can never mix campaigns. The report carries no conversation text or customer data: only
aggregates, agent names, interaction ids and alert types.
"""

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.scope import scoped_select
from app.db.models import Agent, Campaign, Evaluation, Interaction
from app.services.agents import effective_scores, effective_total, is_reviewed
from app.services.evaluation import active_rubric, parse_criteria
from app.services.review import SCORE_TOLERANCE

FAIL_BELOW = 60  # a criterion scored under this counts as failed (same as the "bad" color)
COACH_BELOW = 70.0  # agents averaging under this yesterday are listed for coaching
COACH_MIN_SAMPLE = 2
TOP_ITEMS = 5


@dataclass
class AttentionItem:
    interaction_id: int
    reference: str  # external id (e.g. the Zendesk ticket) or the internal id
    channel: str
    agent_name: str
    score: float | None
    alert_types: list[str]
    has_high_alert: bool
    status: str


@dataclass
class FailedCriterion:
    name: str
    failures: int
    scored: int


@dataclass
class AgentToCoach:
    name: str
    average: float
    analyses: int


@dataclass
class DailyReport:
    campaign_name: str
    report_date: date
    timezone: str
    interactions: int = 0
    analyzed: int = 0
    average_score: float | None = None
    with_high_alerts: int = 0
    reviewed: int = 0
    agreement_rate: float | None = None
    backlog_pending: int = 0
    backlog_on_hold: int = 0
    has_rubric: bool = True
    attention: list[AttentionItem] = field(default_factory=list)
    failed_criteria: list[FailedCriterion] = field(default_factory=list)
    agents_to_coach: list[AgentToCoach] = field(default_factory=list)

    @property
    def coverage(self) -> float | None:
        return round(100 * self.analyzed / self.interactions, 1) if self.interactions else None

    @property
    def is_empty(self) -> bool:
        return self.interactions == 0 and self.reviewed == 0


def day_window(report_date: date, timezone: str) -> tuple[datetime, datetime]:
    """[start, end) of a local calendar day, in UTC."""
    zone = ZoneInfo(timezone)
    start = datetime.combine(report_date, time.min, tzinfo=zone)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def yesterday(timezone: str, now: datetime | None = None) -> date:
    local_now = (now or datetime.now(UTC)).astimezone(ZoneInfo(timezone))
    return local_now.date() - timedelta(days=1)


def build_daily_report(
    db: Session, campaign: Campaign, report_date: date, timezone: str
) -> DailyReport:
    report = DailyReport(campaign.name, report_date, timezone)
    start, end = day_window(report_date, timezone)
    rubric = active_rubric(db, campaign.id)
    report.has_rubric = rubric is not None
    names = {c.id: c.name or c.id for c in parse_criteria(rubric)} if rubric else {}

    interactions = list(
        db.scalars(
            scoped_select(Interaction, campaign.id).where(
                Interaction.occurred_at >= start, Interaction.occurred_at < end
            )
        )
    )
    report.interactions = len(interactions)
    agents = {a.id: a.full_name for a in db.scalars(scoped_select(Agent, campaign.id))}

    evaluations: dict[int, Evaluation] = {}
    if rubric and interactions:
        rows = db.scalars(
            scoped_select(Evaluation, campaign.id).where(
                Evaluation.rubric_id == rubric.id,
                Evaluation.interaction_id.in_([i.id for i in interactions]),
            )
        )
        evaluations = {e.interaction_id: e for e in rows}
    report.analyzed = len(evaluations)

    _fill_quality(report, interactions, evaluations, agents, names)
    _fill_review_activity(db, report, campaign.id, start, end)
    return report


def _fill_quality(
    report: DailyReport,
    interactions: list[Interaction],
    evaluations: dict[int, Evaluation],
    agents: dict[int, str],
    criterion_names: dict[str, str],
) -> None:
    totals: list[float] = []
    by_agent: dict[int, list[float]] = {}
    failures: Counter[str] = Counter()
    scored: Counter[str] = Counter()

    for interaction in interactions:
        evaluation = evaluations.get(interaction.id)
        if evaluation is None:
            continue
        total = effective_total(evaluation)
        if total is not None:
            totals.append(total)
            by_agent.setdefault(interaction.agent_id, []).append(total)
        for criterion_id, value in effective_scores(evaluation).items():
            scored[criterion_id] += 1
            if value < FAIL_BELOW:
                failures[criterion_id] += 1

        alert_types = sorted({str(a.get("type", "alert")) for a in evaluation.alerts})
        high = any(a.get("severity") == "high" for a in evaluation.alerts)
        report.with_high_alerts += int(high)
        if high or (total is not None and total < FAIL_BELOW):
            report.attention.append(
                AttentionItem(
                    interaction_id=interaction.id,
                    reference=interaction.external_id or f"#{interaction.id}",
                    channel=interaction.channel,
                    agent_name=agents.get(interaction.agent_id, "Unknown agent"),
                    score=total,
                    alert_types=alert_types,
                    has_high_alert=high,
                    status=evaluation.status,
                )
            )

    report.average_score = round(sum(totals) / len(totals), 1) if totals else None
    # Worst first: high alerts, then lowest score.
    report.attention.sort(key=lambda item: (not item.has_high_alert, item.score or 0))
    report.attention = report.attention[:TOP_ITEMS]
    report.failed_criteria = [
        FailedCriterion(criterion_names.get(cid, cid), count, scored[cid])
        for cid, count in failures.most_common(TOP_ITEMS)
    ]
    coach = [
        AgentToCoach(agents.get(agent_id, "Unknown agent"), round(sum(v) / len(v), 1), len(v))
        for agent_id, v in by_agent.items()
        if len(v) >= COACH_MIN_SAMPLE and sum(v) / len(v) < COACH_BELOW
    ]
    report.agents_to_coach = sorted(coach, key=lambda a: a.average)[:TOP_ITEMS]


def _fill_review_activity(
    db: Session, report: DailyReport, campaign_id: int, start: datetime, end: datetime
) -> None:
    reviewed = [
        e
        for e in db.scalars(
            scoped_select(Evaluation, campaign_id).where(
                Evaluation.reviewed_at >= start, Evaluation.reviewed_at < end
            )
        )
        if is_reviewed(e)
    ]
    report.reviewed = len(reviewed)
    differences = [
        abs(e.final_total - e.ai_total)
        for e in reviewed
        if e.ai_total is not None and e.final_total is not None
    ]
    if differences:
        agree = sum(1 for d in differences if d <= SCORE_TOLERANCE)
        report.agreement_rate = round(100 * agree / len(differences), 1)

    open_statuses = Counter(
        db.scalars(
            scoped_select(Evaluation, campaign_id)
            .where(Evaluation.status.in_(("pending", "on_hold")))
            .with_only_columns(Evaluation.status)
        )
    )
    report.backlog_pending = open_statuses["pending"]
    report.backlog_on_hold = open_statuses["on_hold"]
