"""add voice assistant fields and calls

Revision ID: e3f5a7c9d1b4
Revises: c2d4f6a8b0e2
Create Date: 2026-10-07 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e3f5a7c9d1b4'
down_revision: Union[str, Sequence[str], None] = 'c2d4f6a8b0e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table("assistants") as batch_op:
        batch_op.add_column(sa.Column("voice_id", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("greeting", sa.String(length=500), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("phone_number", sa.String(length=32), nullable=True))
        batch_op.create_unique_constraint("uq_assistants_phone_number", ["phone_number"])

    with op.batch_alter_table("reservations") as batch_op:
        batch_op.add_column(sa.Column("guest_phone", sa.String(length=32), nullable=True))

    op.create_table(
        "calls",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("assistant_id", sa.Integer(), nullable=True),
        sa.Column("room_name", sa.String(length=255), nullable=False),
        sa.Column("caller_number", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("transcript", sa.Text(), nullable=False, server_default="[]"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("room_name"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("calls")

    with op.batch_alter_table("reservations") as batch_op:
        batch_op.drop_column("guest_phone")

    with op.batch_alter_table("assistants") as batch_op:
        batch_op.drop_constraint("uq_assistants_phone_number", type_="unique")
        batch_op.drop_column("phone_number")
        batch_op.drop_column("greeting")
        batch_op.drop_column("voice_id")
