from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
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
REVIEW_STATUSES = ("pending", "approved", "corrected")


def _in(column: str, values: tuple[str, ...]) -> str:
    options = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({options})"


def _now() -> Any:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    branding: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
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
    content: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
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
    created_at: Mapped[datetime] = _now()
