"""add assistant context

Revision ID: a2c4e6f8b0d3
Revises: f0a2b4c6d8e1
Create Date: 2026-10-09 20:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a2c4e6f8b0d3'
down_revision: Union[str, Sequence[str], None] = 'f0a2b4c6d8e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Zwykłe ADD COLUMN (bez przebudowy tabel) - nowa kolumna jest opcjonalna.
    op.add_column("users", sa.Column("assistant_context", sa.Text(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "assistant_context")
