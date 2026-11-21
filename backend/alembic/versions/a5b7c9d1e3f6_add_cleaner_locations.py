"""add cleaner locations

Revision ID: a5b7c9d1e3f6
Revises: f4a6b8c0d2e5
Create Date: 2026-10-08 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a5b7c9d1e3f6'
down_revision: Union[str, Sequence[str], None] = 'f4a6b8c0d2e5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Domyślnie sprzątający obsługuje wszystkie budynki pracodawcy - tak jak dotychczas.
    op.add_column(
        "users",
        sa.Column("cleans_all_locations", sa.Boolean(), nullable=False, server_default="1"),
    )

    op.create_table(
        "cleaner_locations",
        sa.Column("cleaner_id", sa.Integer(), nullable=False),
        sa.Column("location_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["cleaner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["location_id"], ["locations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("cleaner_id", "location_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("cleaner_locations")
    op.drop_column("users", "cleans_all_locations")
