"""add user roles and room cleanings

Revision ID: f4a6b8c0d2e5
Revises: e3f5a7c9d1b4
Create Date: 2026-10-08 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f4a6b8c0d2e5'
down_revision: Union[str, Sequence[str], None] = 'e3f5a7c9d1b4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Zwykłe ADD COLUMN zamiast batch_alter_table: tabela users nie jest przebudowywana,
    # więc nie ma ryzyka kaskadowego usunięcia powiązanych danych. Klucz obcy employer_id
    # istnieje tylko na poziomie modelu - spójność przy usuwaniu konta pilnuje API (app/admin.py).
    # Dotychczasowe konta zostają klientami - mają dokładnie te same uprawnienia co wcześniej.
    op.add_column("users", sa.Column("role", sa.String(length=20), nullable=False, server_default="client"))
    op.add_column("users", sa.Column("employer_id", sa.Integer(), nullable=True))

    op.create_table(
        "room_cleanings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("cleaned_by_id", sa.Integer(), nullable=True),
        sa.Column("cleaned_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cleaned_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_room_cleanings_room_id", "room_cleanings", ["room_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_room_cleanings_room_id", table_name="room_cleanings")
    op.drop_table("room_cleanings")

    op.drop_column("users", "employer_id")
    op.drop_column("users", "role")
