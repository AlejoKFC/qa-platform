"""evaluations.analyzed_chars: how much of a long conversation the AI read

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-04 02:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006"
down_revision: Union[str, Sequence[str], None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("evaluations", sa.Column("analyzed_chars", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("evaluations", "analyzed_chars")
