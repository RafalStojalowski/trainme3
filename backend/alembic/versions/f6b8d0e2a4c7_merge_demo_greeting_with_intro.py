"""merge demo greeting with intro

Konta demo mają jedno pole na całe powitanie: stały wstęp, odtwarzany dotąd przed własnym powitaniem, staje się
jego częścią. Zmieniają się tylko dane (bez zmiany schematu).

Revision ID: f6b8d0e2a4c7
Revises: e5a7c9d1f3b6
Create Date: 2026-12-12 23:30:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "f6b8d0e2a4c7"
down_revision: Union[str, Sequence[str], None] = "e5a7c9d1f3b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INTRO = "Dzień dobry, z tej strony wirtualny asystent."
FOLLOW_UP = "W czym mogę pomóc?"


def upgrade() -> None:
    # Domyślne pytanie system dodaje sam, więc nie zapisujemy go w treści.
    op.execute(
        sa.text(
            "UPDATE demo_assistants SET greeting = CASE WHEN trim(greeting) IN ('', :follow_up) THEN :intro "
            "ELSE :intro || ' ' || trim(greeting) END"
        ).bindparams(intro=INTRO, follow_up=FOLLOW_UP)
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE demo_assistants SET greeting = trim(substr(greeting, length(:intro) + 1)) "
            "WHERE substr(greeting, 1, length(:intro)) = :intro"
        ).bindparams(intro=INTRO)
    )
