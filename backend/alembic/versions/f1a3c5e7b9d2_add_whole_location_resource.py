"""add whole location resource (accommodation without rooms)

Revision ID: f1a3c5e7b9d2
Revises: 96103c4121b5
Create Date: 2026-11-21 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f1a3c5e7b9d2'
down_revision: Union[str, Sequence[str], None] = '96103c4121b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Zasoby „cały lokal” tworzy aplikacja, gdy konto wyłączy pokoje w konfiguratorze - istniejące pokoje
    # zostają zwykłymi zasobami.
    with op.batch_alter_table("resources") as batch:
        batch.add_column(sa.Column("is_whole_location", sa.Boolean(), nullable=False, server_default="0"))


def downgrade() -> None:
    """Downgrade schema."""
    # Bez kolumny nie da się odróżnić „całego lokalu” od pokoju - usuwamy te zasoby razem z ich rezerwacjami.
    for statement in (
        "DELETE FROM bookings WHERE resource_id IN (SELECT id FROM resources WHERE is_whole_location = :whole)",
        "DELETE FROM offering_resources WHERE resource_id IN (SELECT id FROM resources WHERE is_whole_location = :whole)",
        "DELETE FROM room_cleanings WHERE room_id IN (SELECT id FROM resources WHERE is_whole_location = :whole)",
        "DELETE FROM resources WHERE is_whole_location = :whole",
    ):
        op.execute(sa.text(statement).bindparams(whole=True))
    with op.batch_alter_table("resources") as batch:
        batch.drop_column("is_whole_location")
