"""remove assistant locations and max concurrent calls

Revision ID: d8e0f2a4b6c9
Revises: c7d9e1f3a5b8
Create Date: 2026-10-09 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'd8e0f2a4b6c9'
down_revision: Union[str, Sequence[str], None] = 'c7d9e1f3a5b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Asystent obsługuje teraz wszystkie obiekty właściciela, więc przypisania do budynków
    # i limit równoległych rozmów przestają być potrzebne.
    op.drop_table("assistant_locations")
    # Natywne DROP COLUMN zamiast batch_alter_table: batch przebudowuje tabelę, a przy włączonych
    # kluczach obcych usunięcie "assistants" wyzerowałoby assistant_id w rezerwacjach i rozmowach.
    op.execute("ALTER TABLE assistants DROP COLUMN max_concurrent_calls")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column(
        "assistants",
        sa.Column("max_concurrent_calls", sa.Integer(), nullable=False, server_default="1"),
    )
    op.create_table(
        "assistant_locations",
        sa.Column("assistant_id", sa.Integer(), nullable=False),
        sa.Column("location_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["location_id"], ["locations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("assistant_id", "location_id"),
    )
