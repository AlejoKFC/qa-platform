"""daily email report runs

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-03 11:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "report_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("recipients", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("requested_by_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.CheckConstraint(
            "trigger IN ('scheduled', 'manual')", name=op.f("ck_report_runs_trigger_valid")
        ),
        sa.CheckConstraint("status IN ('sent', 'failed')", name=op.f("ck_report_runs_status_valid")),
        sa.ForeignKeyConstraint(
            ["campaign_id"],
            ["campaigns.id"],
            name=op.f("fk_report_runs_campaign_id_campaigns"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_id"],
            ["staff_users.id"],
            name=op.f("fk_report_runs_requested_by_id_staff_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_report_runs")),
    )
    op.create_index(
        "ix_report_runs_campaign_created", "report_runs", ["campaign_id", "created_at"]
    )
    op.create_index(
        "uq_report_runs_scheduled_sent",
        "report_runs",
        ["campaign_id", "report_date"],
        unique=True,
        postgresql_where=sa.text("trigger = 'scheduled' AND status = 'sent'"),
    )


def downgrade() -> None:
    op.drop_index("uq_report_runs_scheduled_sent", table_name="report_runs")
    op.drop_index("ix_report_runs_campaign_created", table_name="report_runs")
    op.drop_table("report_runs")
