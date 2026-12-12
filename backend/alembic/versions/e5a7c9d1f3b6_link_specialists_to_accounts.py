"""link specialists to accounts

Lekarz gabinetu to jedna osoba: specjalista (lokalizacje, godziny pracy) i konto do logowania (rola doctor).

Revision ID: e5a7c9d1f3b6
Revises: d4f6b8c0e2a5
Create Date: 2026-12-12 23:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "e5a7c9d1f3b6"
down_revision: Union[str, Sequence[str], None] = "d4f6b8c0e2a5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Zwykłe ADD COLUMN, bez przebudowy tabeli i klucza obcego - powiązanie czyści app/core/doctors.py.
    op.add_column("specialists", sa.Column("account_id", sa.Integer(), nullable=True))
    op.create_index("uq_specialists_account_id", "specialists", ["account_id"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_specialists_account_id", table_name="specialists")
    op.drop_column("specialists", "account_id")
