"""Validates, anonymizes and stores incoming interactions for ONE campaign.

Every source (CSV today, a Zendesk connector later) hands over `IncomingRow`s and gets the same
treatment: bad rows are reported and skipped, rows already loaded are skipped (importing the
same export twice is harmless), customer data is removed before anything touches the database,
and agents are matched by their id or full name (or created).
"""

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.scope import scoped_select
from app.db.models import Agent, Campaign, ImportBatch, Interaction
from app.ingest.csv_source import IncomingRow
from app.ingest.redact import redact
from app.services.admin import enabled_channels

MAX_ID_CHARS = 120
MAX_NAME_CHARS = 120
MAX_TRANSCRIPT_CHARS = 50_000
MAX_ERRORS_SHOWN = 50
CHANNEL_ALIASES = {"email": "ticket"}  # in Zendesk an email arrives as a ticket
FUTURE_TOLERANCE = timedelta(minutes=10)  # clock differences between systems
AGENT_LINE = re.compile(r"^\s*agent\s*:", re.IGNORECASE | re.MULTILINE)


class RowError(ValueError):
    pass


@dataclass
class ImportSummary:
    rows: int = 0
    imported: int = 0  # in a dry run: how many WOULD be imported
    skipped_existing: int = 0
    new_agents: list[str] = field(default_factory=list)
    errors: int = 0
    error_messages: list[str] = field(default_factory=list)
    redactions: Counter[str] = field(default_factory=Counter)
    dry_run: bool = False
    batch_id: int | None = None

    def add_error(self, row: int, message: str) -> None:
        self.errors += 1
        if len(self.error_messages) < MAX_ERRORS_SHOWN:
            self.error_messages.append(f"Row {row}: {message}")


@dataclass
class _Clean:
    external_id: str
    channel: str
    agent_name: str
    agent_external_id: str | None
    occurred_at: datetime
    transcript: str


def _spaces(text: str) -> str:
    return " ".join(text.split())


def _parse_moment(raw: str, timezone: ZoneInfo, now: datetime) -> datetime:
    try:
        moment = datetime.fromisoformat(raw.strip())
    except ValueError as error:
        raise RowError(
            f"occurred_at '{raw.strip()[:40]}' is not a date (use 2026-12-03T14:05:00-05:00)"
        ) from error
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone)  # no offset: the operation's time zone
    if moment > now + FUTURE_TOLERANCE:
        raise RowError("occurred_at is in the future")
    return moment


def _clean(row: IncomingRow, channels: list[str], timezone: ZoneInfo, now: datetime) -> _Clean:
    external_id = row.external_id.strip()
    if not external_id:
        raise RowError("external_id is empty (it is what prevents loading a case twice)")
    if len(external_id) > MAX_ID_CHARS:
        raise RowError(f"external_id is longer than {MAX_ID_CHARS} characters")
    channel = row.channel.strip().lower()
    channel = CHANNEL_ALIASES.get(channel, channel)
    if channel not in channels:
        raise RowError(
            f"channel '{row.channel.strip()[:20]}' is not enabled for this campaign "
            f"(use {' or '.join(channels)})"
        )
    agent_name = _spaces(row.agent_name)
    if not agent_name:
        raise RowError("agent_name is empty")
    if len(agent_name) > MAX_NAME_CHARS:
        raise RowError(f"agent_name is longer than {MAX_NAME_CHARS} characters")
    agent_external_id = row.agent_external_id.strip() or None
    if agent_external_id and len(agent_external_id) > MAX_ID_CHARS:
        raise RowError(f"agent_id is longer than {MAX_ID_CHARS} characters")
    transcript = row.transcript.replace("\r\n", "\n").strip()
    if not transcript:
        raise RowError("transcript is empty")
    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        raise RowError(f"transcript is longer than {MAX_TRANSCRIPT_CHARS:,} characters")
    if not AGENT_LINE.search(transcript):
        raise RowError("transcript has no 'Agent:' lines, so there is nothing to evaluate")
    return _Clean(
        external_id=external_id,
        channel=channel,
        agent_name=agent_name,
        agent_external_id=agent_external_id,
        occurred_at=_parse_moment(row.occurred_at, timezone, now),
        transcript=transcript,
    )


class _Agents:
    """Finds the agent of each row: by external id first (names change), then by full name."""

    def __init__(self, db: Session, campaign: Campaign) -> None:
        self._db = db
        self._campaign = campaign
        self.by_external: dict[str, Agent] = {}
        self.by_name: dict[str, Agent] = {}
        self.created: list[str] = []
        for agent in db.scalars(scoped_select(Agent, campaign.id)):
            self._remember(agent)

    def _remember(self, agent: Agent) -> None:
        if agent.external_id:
            self.by_external[agent.external_id] = agent
        self.by_name.setdefault(agent.full_name.casefold(), agent)

    def resolve(self, name: str, external_id: str | None) -> Agent:
        if external_id and external_id in self.by_external:
            return self.by_external[external_id]
        agent = self.by_name.get(name.casefold())
        if agent is not None and (external_id is None or agent.external_id is None):
            if external_id:
                agent.external_id = external_id  # first time we learn its id
                self.by_external[external_id] = agent
            return agent
        agent = Agent(campaign_id=self._campaign.id, full_name=name, external_id=external_id)
        self._db.add(agent)
        self._db.flush()
        self.created.append(name)
        self._remember(agent)
        return agent


def _existing_ids(db: Session, campaign: Campaign, ids: set[str]) -> set[str]:
    if not ids:
        return set()
    found = db.scalars(
        scoped_select(Interaction, campaign.id)
        .with_only_columns(Interaction.external_id)
        .where(Interaction.external_id.in_(ids))
    )
    return {external_id for external_id in found if external_id is not None}


def ingest(
    db: Session,
    campaign: Campaign,
    rows: list[IncomingRow],
    *,
    created_by: str,
    timezone: str,
    filename: str | None = None,
    raw: bytes | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
) -> ImportSummary:
    """All or nothing at the database level: valid rows are saved together in one commit."""
    now = now or datetime.now(UTC)
    summary = ImportSummary(rows=len(rows), dry_run=dry_run)
    # Two imports of the same campaign at once would race on the same external ids.
    db.execute(select(func.pg_advisory_xact_lock(campaign.id)))
    channels = enabled_channels(campaign)
    zone = ZoneInfo(timezone)
    existing = _existing_ids(db, campaign, {r.external_id.strip() for r in rows})
    agents = _Agents(db, campaign)
    seen: dict[str, int] = {}
    batch = ImportBatch(
        campaign_id=campaign.id,
        source="csv",
        filename=(filename or "")[:255] or None,
        sha256=hashlib.sha256(raw).hexdigest() if raw is not None else None,
        rows=len(rows),
        imported=0,
        skipped_existing=0,
        errors=0,
        new_agents=0,
        redactions={},
        created_by=created_by,
    )
    db.add(batch)
    db.flush()

    for row in rows:
        try:
            clean = _clean(row, channels, zone, now)
        except RowError as error:
            summary.add_error(row.row, str(error))
            continue
        if clean.external_id in existing:
            summary.skipped_existing += 1
            continue
        if clean.external_id in seen:
            summary.add_error(
                row.row, f"external_id repeats row {seen[clean.external_id]} of this file"
            )
            continue
        seen[clean.external_id] = row.row
        redacted = redact(clean.transcript)
        summary.redactions.update(redacted.counts)
        agent = agents.resolve(clean.agent_name, clean.agent_external_id)
        db.add(
            Interaction(
                campaign_id=campaign.id,
                external_id=clean.external_id,
                channel=clean.channel,
                agent_id=agent.id,
                content=redacted.text,
                occurred_at=clean.occurred_at,
                import_batch_id=batch.id,
            )
        )
        summary.imported += 1

    summary.new_agents = agents.created
    if dry_run:
        db.rollback()
        return summary
    batch.imported = summary.imported
    batch.skipped_existing = summary.skipped_existing
    batch.errors = summary.errors
    batch.new_agents = len(agents.created)
    batch.redactions = dict(summary.redactions)
    db.commit()
    summary.batch_id = batch.id
    return summary


def recent_batches(db: Session, campaign: Campaign, limit: int = 10) -> list[ImportBatch]:
    return list(
        db.scalars(
            scoped_select(ImportBatch, campaign.id)
            .order_by(ImportBatch.created_at.desc(), ImportBatch.id.desc())
            .limit(limit)
        )
    )
