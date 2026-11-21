"""add call outcomes and call settings

Revision ID: f0a2b4c6d8e1
Revises: e9f1a3b5c7d0
Create Date: 2026-10-09 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f0a2b4c6d8e1'
down_revision: Union[str, Sequence[str], None] = 'e9f1a3b5c7d0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Zwykłe ADD COLUMN (bez przebudowy tabel) - nowe kolumny są opcjonalne.
    op.add_column("calls", sa.Column("outcome", sa.String(length=20), nullable=True))
    op.add_column("calls", sa.Column("failure_reason", sa.String(length=40), nullable=True))
    op.add_column("users", sa.Column("call_intro", sa.String(length=500), nullable=True))
    op.add_column("users", sa.Column("handoff_number", sa.String(length=32), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "handoff_number")
    op.drop_column("users", "call_intro")
    op.drop_column("calls", "failure_reason")
    op.drop_column("calls", "outcome")
