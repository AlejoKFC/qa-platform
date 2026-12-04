"""agentes con nombre completo y canal 'ticket'

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agents",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("campaign_id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("external_id", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["campaign_id"],
            ["campaigns.id"],
            name=op.f("fk_agents_campaign_id_campaigns"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agents")),
        sa.UniqueConstraint("id", "campaign_id", name="uq_agents_id_campaign"),
    )
    op.create_index("ix_agents_campaign_name", "agents", ["campaign_id", "full_name"])

    # Datos: cada nombre distinto por campaña pasa a ser un agente y se enlaza.
    op.add_column("interactions", sa.Column("agent_id", sa.Integer(), nullable=True))
    op.execute(
        "INSERT INTO agents (campaign_id, full_name) "
        "SELECT DISTINCT campaign_id, agent_name FROM interactions"
    )
    op.execute(
        "UPDATE interactions i SET agent_id = a.id FROM agents a "
        "WHERE a.campaign_id = i.campaign_id AND a.full_name = i.agent_name"
    )
    op.alter_column("interactions", "agent_id", nullable=False)
    op.create_foreign_key(
        "fk_interactions_agent_campaign",
        "interactions",
        "agents",
        ["agent_id", "campaign_id"],
        ["id", "campaign_id"],
    )
    op.drop_column("interactions", "agent_name")

    # Canal: 'email' pasa a 'ticket'.
    op.drop_constraint(op.f("ck_interactions_channel_valid"), "interactions", type_="check")
    op.execute("UPDATE interactions SET channel = 'ticket' WHERE channel = 'email'")
    op.create_check_constraint(
        op.f("ck_interactions_channel_valid"), "interactions", "channel IN ('chat', 'ticket')"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_interactions_channel_valid"), "interactions", type_="check")
    op.execute("UPDATE interactions SET channel = 'email' WHERE channel = 'ticket'")
    op.create_check_constraint(
        op.f("ck_interactions_channel_valid"), "interactions", "channel IN ('chat', 'email')"
    )

    op.add_column("interactions", sa.Column("agent_name", sa.String(length=80), nullable=True))
    op.execute(
        "UPDATE interactions i SET agent_name = LEFT(a.full_name, 80) FROM agents a "
        "WHERE a.id = i.agent_id AND a.campaign_id = i.campaign_id"
    )
    op.alter_column("interactions", "agent_name", nullable=False)
    op.drop_constraint("fk_interactions_agent_campaign", "interactions", type_="foreignkey")
    op.drop_column("interactions", "agent_id")
    op.drop_index("ix_agents_campaign_name", table_name="agents")
    op.drop_table("agents")
