"""add specialists

Specjalista (gabinety) może przyjmować w kilku lokalizacjach: zasoby tej samej osoby łączy specialist_id, a każdy
z nich ma własne godziny pracy. Istniejący specjaliści dostają po jednym wpisie.

Revision ID: d4f6b8c0e2a5
Revises: c3e5a7b9d1f4
Create Date: 2026-12-12 22:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "d4f6b8c0e2a5"
down_revision: Union[str, Sequence[str], None] = "c3e5a7b9d1f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "specialists",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    )
    op.create_index("ix_specialists_user_id", "specialists", ["user_id"])
    # Zwykłe ADD COLUMN zamiast batch_alter_table: przebudowa tabeli resources mogłaby kaskadowo usunąć rezerwacje.
    op.add_column("resources", sa.Column("specialist_id", sa.Integer(), nullable=True))
    op.add_column("resources", sa.Column("working_hours", sa.Text(), nullable=True))

    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            "SELECT resources.id, locations.user_id FROM resources "
            "JOIN locations ON locations.id = resources.location_id WHERE locations.venue_type = :venue_type"
        ),
        {"venue_type": "clinic"},
    ).all()
    # Tabela specialists jest nowa i pusta, więc identyfikatory nadajemy po kolei.
    for specialist_id, (resource_id, user_id) in enumerate(rows, start=1):
        conn.execute(
            sa.text("INSERT INTO specialists (id, user_id) VALUES (:specialist_id, :user_id)"),
            {"specialist_id": specialist_id, "user_id": user_id},
        )
        conn.execute(
            sa.text("UPDATE resources SET specialist_id = :specialist_id WHERE id = :resource_id"),
            {"specialist_id": specialist_id, "resource_id": resource_id},
        )

    # Jedna osoba ma w danej lokalizacji najwyżej jeden zasób.
    op.create_index("uq_resources_specialist_location", "resources", ["specialist_id", "location_id"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_resources_specialist_location", table_name="resources")
    op.drop_column("resources", "working_hours")
    op.drop_column("resources", "specialist_id")
    op.drop_index("ix_specialists_user_id", table_name="specialists")
    op.drop_table("specialists")
