"""add call reports

Podsumowania rozmów przygotowywane przez Gemini (strona „Raporty”). Osobna tabela, więc istniejące
rozmowy pozostają bez zmian - podsumowanie starszej rozmowy można zlecić przyciskiem na stronie.

Revision ID: b1d3f5a7c9e2
Revises: a9c1e3f5b7d0
Create Date: 2026-12-12 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "b1d3f5a7c9e2"
down_revision: Union[str, Sequence[str], None] = "a9c1e3f5b7d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "call_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("call_id", sa.Integer(), sa.ForeignKey("calls.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("claimed_at", sa.DateTime(), nullable=True),
        sa.Column("generated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("call_id", name="uq_call_reports_call"),
    )
    op.create_index("ix_call_reports_status", "call_reports", ["status"])


def downgrade() -> None:
    op.drop_index("ix_call_reports_status", table_name="call_reports")
    op.drop_table("call_reports")
