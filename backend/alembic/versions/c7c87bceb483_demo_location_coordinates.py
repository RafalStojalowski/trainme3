"""demo location coordinates

Revision ID: c7c87bceb483
Revises: 30ab922bec50
Create Date: 2026-11-21 19:42:17.388671

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c7c87bceb483'
down_revision: Union[str, Sequence[str], None] = '30ab922bec50'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Zwykłe ADD COLUMN z domyślnym środkiem Warszawy - istniejące lokale demo ustawią pinezkę przy edycji.
    op.add_column(
        "demo_locations", sa.Column("latitude", sa.Float(), server_default="52.2297", nullable=False)
    )
    op.add_column(
        "demo_locations", sa.Column("longitude", sa.Float(), server_default="21.0122", nullable=False)
    )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("demo_locations") as batch_op:
        batch_op.drop_column("longitude")
        batch_op.drop_column("latitude")
