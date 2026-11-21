"""demo test calls

Revision ID: 6da7d151cf03
Revises: c7c87bceb483
Create Date: 2026-11-21 19:49:20.380517

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6da7d151cf03'
down_revision: Union[str, Sequence[str], None] = 'c7c87bceb483'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "demo_calls",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ended_at", sa.DateTime(), nullable=False),
        sa.Column("transcript", sa.Text(), server_default="[]", nullable=False),
        sa.Column("outcome", sa.String(length=20), server_default="info", nullable=False),
        sa.Column("ended", sa.Boolean(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["demo_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_demo_calls_account_id", "demo_calls", ["account_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_demo_calls_account_id", table_name="demo_calls")
    op.drop_table("demo_calls")
