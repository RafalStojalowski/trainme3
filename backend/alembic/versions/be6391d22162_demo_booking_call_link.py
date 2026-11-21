"""demo booking call link

Revision ID: be6391d22162
Revises: 6da7d151cf03
Create Date: 2026-11-21 20:02:01.308642

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'be6391d22162'
down_revision: Union[str, Sequence[str], None] = '6da7d151cf03'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # SQLite nie dodaje klucza obcego przez ALTER TABLE - batch przebudowuje tabelę z zachowaniem danych.
    with op.batch_alter_table("demo_bookings") as batch_op:
        batch_op.add_column(sa.Column("call_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_demo_bookings_call_id_demo_calls", "demo_calls", ["call_id"], ["id"], ondelete="SET NULL"
        )
        batch_op.create_index("ix_demo_bookings_call_id", ["call_id"])


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("demo_bookings") as batch_op:
        batch_op.drop_index("ix_demo_bookings_call_id")
        batch_op.drop_constraint("fk_demo_bookings_call_id_demo_calls", type_="foreignkey")
        batch_op.drop_column("call_id")
