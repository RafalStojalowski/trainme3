"""demo setup and fixed voice

Revision ID: 30ab922bec50
Revises: 45b08a0f062f
Create Date: 2026-11-21 19:29:56.512203

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '30ab922bec50'
down_revision: Union[str, Sequence[str], None] = '45b08a0f062f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Zwykłe ADD COLUMN - istniejące konta pokazowe zobaczą konfigurację przy najbliższym logowaniu.
    op.add_column("demo_accounts", sa.Column("configured_at", sa.DateTime(), nullable=True))
    # W wersji pokazowej dostępny jest tylko jeden głos.
    op.execute(sa.text("UPDATE demo_assistants SET voice = :voice").bindparams(voice="Wojciech"))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("demo_accounts") as batch_op:
        batch_op.drop_column("configured_at")
