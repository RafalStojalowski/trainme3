"""add location venue type and offerings

Revision ID: e7a9c1d3f5b8
Revises: d5f7b9c1e3a6
Create Date: 2026-11-21 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e7a9c1d3f5b8'
down_revision: Union[str, Sequence[str], None] = 'd5f7b9c1e3a6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Wszystkie dotychczasowe lokale to noclegi.
    op.add_column(
        "locations", sa.Column("venue_type", sa.String(length=20), server_default="accommodation", nullable=False)
    )
    op.create_table(
        "offerings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("location_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=500), server_default="", nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("price", sa.Float(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="1", nullable=False),
        sa.ForeignKeyConstraint(["location_id"], ["locations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_offerings_location_id", "offerings", ["location_id"])
    op.create_table(
        "offering_resources",
        sa.Column("offering_id", sa.Integer(), nullable=False),
        sa.Column("resource_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["offering_id"], ["offerings.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("offering_id", "resource_id"),
    )
    # SQLite nie dodaje klucza obcego przez ALTER TABLE - batch przebudowuje tabelę z zachowaniem danych.
    with op.batch_alter_table("bookings") as batch_op:
        batch_op.add_column(sa.Column("offering_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_bookings_offering_id_offerings", "offerings", ["offering_id"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("bookings") as batch_op:
        batch_op.drop_constraint("fk_bookings_offering_id_offerings", type_="foreignkey")
        batch_op.drop_column("offering_id")
    op.drop_table("offering_resources")
    op.drop_index("ix_offerings_location_id", table_name="offerings")
    op.drop_table("offerings")
    with op.batch_alter_table("locations") as batch_op:
        batch_op.drop_column("venue_type")
