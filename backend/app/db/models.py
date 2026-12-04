from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

CHANNELS = ("chat", "ticket")  # el correo entra como ticket (p. ej. en Zendesk)
RUBRIC_STATUSES = ("draft", "active", "archived")
REVIEW_STATUSES = ("pending", "on_hold", "approved", "corrected")
CAMPAIGN_STATUSES = ("draft", "pending_approval", "active", "rejected")
STAFF_ROLES = ("developer", "manager")
UPLOAD_STATUSES = ("pending", "succeeded", "failed")
REPORT_TRIGGERS = ("scheduled", "manual")
REPORT_STATUSES = ("sent", "failed")
JOB_STATUSES = ("ok", "failed")
IMPORT_SOURCES = ("csv",)  # "zendesk" when the connector exists


def _in(column: str, values: tuple[str, ...]) -> str:
    options = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({options})"


def _now() -> Any:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class StaffUser(Base):
    """Developers (set up campaigns) and managers (approve them). Never see conversations."""

    __tablename__ = "staff_users"
    __table_args__ = (CheckConstraint(_in("role", STAFF_ROLES), name="role_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(60), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    display_name: Mapped[str] = mapped_column(String(120))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = _now()


class Campaign(Base):
    __tablename__ = "campaigns"
    __table_args__ = (CheckConstraint(_in("status", CAMPAIGN_STATUSES), name="status_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    branding: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="active", server_default="active")
    department: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(10), default="en", server_default="en")
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"))
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class RubricUpload(Base):
    """Archivo de rúbrica que sube un developer y su análisis. El archivo se guarda (máx. 2 MB)
    para poder reintentar el análisis sin volver a subirlo."""

    __tablename__ = "rubric_uploads"
    __table_args__ = (
        CheckConstraint(_in("analysis_status", UPLOAD_STATUSES), name="analysis_status_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("staff_users.id"))
    analysis_status: Mapped[str] = mapped_column(String(20), default="pending")
    analysis_method: Mapped[str | None] = mapped_column(String(20))
    analysis_error: Mapped[str | None] = mapped_column(Text)
    analysis_hints: Mapped[list[str]] = mapped_column(JSONB, default=list)
    criteria: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    warnings: Mapped[list[str]] = mapped_column(JSONB, default=list)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(60), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="RESTRICT"))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = _now()

    campaign: Mapped[Campaign] = relationship()


class Rubric(Base):
    __tablename__ = "rubrics"
    __table_args__ = (
        UniqueConstraint("campaign_id", "version", name="uq_rubrics_campaign_version"),
        UniqueConstraint("id", "campaign_id", name="uq_rubrics_id_campaign"),
        CheckConstraint(_in("status", RUBRIC_STATUSES), name="status_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(Integer)
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    source_filename: Mapped[str | None] = mapped_column(String(255))  # archivo de la empresa
    source_sha256: Mapped[str | None] = mapped_column(String(64))
    analysis_method: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = _now()


class Agent(Base):
    """Agente de la campaña. El nombre completo es el que se usa para buscar y rankear."""

    __tablename__ = "agents"
    __table_args__ = (
        UniqueConstraint("id", "campaign_id", name="uq_agents_id_campaign"),
        Index("ix_agents_campaign_name", "campaign_id", "full_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    full_name: Mapped[str] = mapped_column(String(120))
    external_id: Mapped[str | None] = mapped_column(String(120))  # p. ej. id del usuario en Zendesk
    created_at: Mapped[datetime] = _now()


class Interaction(Base):
    __tablename__ = "interactions"
    __table_args__ = (
        UniqueConstraint("id", "campaign_id", name="uq_interactions_id_campaign"),
        UniqueConstraint("campaign_id", "external_id", name="uq_interactions_campaign_external"),
        CheckConstraint(_in("channel", CHANNELS), name="channel_valid"),
        # La BD garantiza que el agente pertenece a la misma campaña que la interacción.
        ForeignKeyConstraint(
            ["agent_id", "campaign_id"],
            ["agents.id", "agents.campaign_id"],
            name="fk_interactions_agent_campaign",
        ),
        Index("ix_interactions_campaign_occurred", "campaign_id", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    external_id: Mapped[str | None] = mapped_column(String(120))  # p. ej. id del ticket en Zendesk
    channel: Mapped[str] = mapped_column(String(10))
    agent_id: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)  # already anonymized when it comes from an import
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Which import brought it in (None = demo data): answers "where did this come from?".
    import_batch_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_batches.id", ondelete="SET NULL"), index=True
    )
    created_at: Mapped[datetime] = _now()


class Evaluation(Base):
    """Resultado de la IA para una interacción y la revisión del analista."""

    __tablename__ = "evaluations"
    __table_args__ = (
        UniqueConstraint("interaction_id", "rubric_id", name="uq_evaluations_interaction_rubric"),
        # Garantía a nivel de BD: una evaluación no puede mezclar campañas.
        ForeignKeyConstraint(
            ["interaction_id", "campaign_id"],
            ["interactions.id", "interactions.campaign_id"],
            name="fk_evaluations_interaction_campaign",
        ),
        ForeignKeyConstraint(
            ["rubric_id", "campaign_id"],
            ["rubrics.id", "rubrics.campaign_id"],
            name="fk_evaluations_rubric_campaign",
        ),
        CheckConstraint(_in("status", REVIEW_STATUSES), name="status_valid"),
        Index("ix_evaluations_campaign_status", "campaign_id", "status"),
        Index("ix_evaluations_campaign_topic", "campaign_id", "topic"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    interaction_id: Mapped[int] = mapped_column(Integer)
    rubric_id: Mapped[int] = mapped_column(Integer)
    ai_scores: Mapped[dict[str, Any]] = mapped_column(JSONB)
    ai_total: Mapped[float | None] = mapped_column(Float)
    alerts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    final_scores: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_seconds: Mapped[int | None] = mapped_column(Integer)  # base del "tiempo ahorrado"
    final_total: Mapped[float | None] = mapped_column(Float)
    review_note: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(40), default="unknown", server_default="unknown")
    # Characters of the conversation the AI actually read; None = all of it (no partial analysis).
    analyzed_chars: Mapped[int | None] = mapped_column(Integer)
    topic: Mapped[str | None] = mapped_column(String(60))  # main contact reason (closed list)
    # When the high-severity alert of this analysis was posted to Slack (None = not yet).
    slack_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class ReportRun(Base):
    """Cada intento de enviar el reporte diario de una campaña (historial y anti-duplicados)."""

    __tablename__ = "report_runs"
    __table_args__ = (
        CheckConstraint(_in("trigger", REPORT_TRIGGERS), name="trigger_valid"),
        CheckConstraint(_in("status", REPORT_STATUSES), name="status_valid"),
        # El envío automático sale una sola vez por campaña y día; los manuales se pueden repetir.
        Index(
            "uq_report_runs_scheduled_sent",
            "campaign_id",
            "report_date",
            unique=True,
            postgresql_where="trigger = 'scheduled' AND status = 'sent'",
        ),
        Index("ix_report_runs_campaign_created", "campaign_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id", ondelete="CASCADE"))
    report_date: Mapped[date] = mapped_column(Date)
    trigger: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    recipients: Mapped[list[str]] = mapped_column(JSONB, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    requested_by_id: Mapped[int | None] = mapped_column(ForeignKey("staff_users.id"))
    created_at: Mapped[datetime] = _now()


class JobRun(Base):
    """One run of a scheduled job (e.g. nightly evaluation): proof that it ran and what it did."""

    __tablename__ = "job_runs"
    __table_args__ = (
        CheckConstraint(_in("status", JOB_STATUSES), name="status_valid"),
        # A job succeeds at most once per local day; failed attempts are kept for diagnosis.
        Index(
            "uq_job_runs_ok_per_day",
            "job",
            "run_date",
            unique=True,
            postgresql_where="status = 'ok'",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job: Mapped[str] = mapped_column(String(40))
    run_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20))
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = _now()


class ImportBatch(Base):
    """One import of interactions: who loaded what, when, and what happened to each row.

    Only the counts are kept (never the file): the conversations live in `interactions`,
    already anonymized, and the original file with customer data is not stored anywhere.
    """

    __tablename__ = "import_batches"
    __table_args__ = (CheckConstraint(_in("source", IMPORT_SOURCES), name="source_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    campaign_id: Mapped[int] = mapped_column(
        ForeignKey("campaigns.id", ondelete="CASCADE"), index=True
    )
    source: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str | None] = mapped_column(String(255))
    sha256: Mapped[str | None] = mapped_column(String(64))
    rows: Mapped[int] = mapped_column(Integer)
    imported: Mapped[int] = mapped_column(Integer)
    skipped_existing: Mapped[int] = mapped_column(Integer)
    errors: Mapped[int] = mapped_column(Integer)
    new_agents: Mapped[int] = mapped_column(Integer)
    redactions: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict)
    created_by: Mapped[str] = mapped_column(String(120))  # staff username, or "cli"
    created_at: Mapped[datetime] = _now()
