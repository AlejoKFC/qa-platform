"""import_batches (history of interaction imports) and interactions.import_batch_id

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-04 21:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: Union[str, Sequence[str], None] = "0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "import_batches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("imported", sa.Integer(), nullable=False),
        sa.Column("skipped_existing", sa.Integer(), nullable=False),
        sa.Column("errors", sa.Integer(), nullable=False),
        sa.Column("new_agents", sa.Integer(), nullable=False),
        sa.Column("redactions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_by", sa.String(length=120), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("source IN ('csv')", name=op.f("ck_import_batches_source_valid")),
        sa.ForeignKeyConstraint(
            ["campaign_id"],
            ["campaigns.id"],
            name=op.f("fk_import_batches_campaign_id_campaigns"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_batches")),
    )
    op.create_index(
        op.f("ix_import_batches_campaign_id"), "import_batches", ["campaign_id"]
    )
    op.add_column("interactions", sa.Column("import_batch_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_interactions_import_batch_id_import_batches"),
        "interactions",
        "import_batches",
        ["import_batch_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_interactions_import_batch_id"), "interactions", ["import_batch_id"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_interactions_import_batch_id"), table_name="interactions")
    op.drop_constraint(
        op.f("fk_interactions_import_batch_id_import_batches"), "interactions", type_="foreignkey"
    )
    op.drop_column("interactions", "import_batch_id")
    op.drop_index(op.f("ix_import_batches_campaign_id"), table_name="import_batches")
    op.drop_table("import_batches")
