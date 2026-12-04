"""evaluations.topic (contact reason) and evaluations.slack_notified_at

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-04 17:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008"
down_revision: Union[str, Sequence[str], None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("evaluations", sa.Column("topic", sa.String(length=60), nullable=True))
    op.add_column(
        "evaluations",
        sa.Column("slack_notified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_evaluations_campaign_topic", "evaluations", ["campaign_id", "topic"]
    )


def downgrade() -> None:
    op.drop_index("ix_evaluations_campaign_topic", table_name="evaluations")
    op.drop_column("evaluations", "slack_notified_at")
    op.drop_column("evaluations", "topic")
