"""add call recordings and reservation status

Revision ID: e9f1a3b5c7d0
Revises: d8e0f2a4b6c9
Create Date: 2026-10-09 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e9f1a3b5c7d0'
down_revision: Union[str, Sequence[str], None] = 'd8e0f2a4b6c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("calls", sa.Column("recording_file", sa.String(length=255), nullable=True))
    # Dotychczasowe rezerwacje są potwierdzone; "pending" dostają tylko nowe, przyjęte przez asystenta.
    op.add_column(
        "reservations",
        sa.Column("status", sa.String(length=20), nullable=False, server_default="confirmed"),
    )
    # Zwykłe ADD COLUMN (bez przebudowy tabeli) - klucz obcy do calls istnieje tylko na poziomie modelu.
    op.add_column("reservations", sa.Column("call_id", sa.Integer(), nullable=True))
    op.create_index("ix_reservations_call_id", "reservations", ["call_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_reservations_call_id", table_name="reservations")
    op.drop_column("reservations", "call_id")
    op.drop_column("reservations", "status")
    op.drop_column("calls", "recording_file")
