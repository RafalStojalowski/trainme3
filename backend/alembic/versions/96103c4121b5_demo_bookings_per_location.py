"""demo bookings per location

Revision ID: 96103c4121b5
Revises: be6391d22162
Create Date: 2026-11-21 20:09:01.184034

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '96103c4121b5'
down_revision: Union[str, Sequence[str], None] = 'be6391d22162'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _create_bookings_table(name: str, parent_table: str, parent_column: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(parent_column, sa.Integer(), nullable=False),
        sa.Column("guest_name", sa.String(length=255), nullable=False),
        sa.Column("check_in", sa.Date(), nullable=False),
        sa.Column("check_out", sa.Date(), nullable=False),
        sa.Column("call_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint([parent_column], [f"{parent_table}.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["call_id"], ["demo_calls.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )


def upgrade() -> None:
    """Upgrade schema."""
    # 1. Cena i liczba gości przechodzą z pokoi na lokal (największa pojemność, najniższa cena).
    op.add_column("demo_locations", sa.Column("capacity", sa.Integer(), server_default="4", nullable=False))
    op.add_column("demo_locations", sa.Column("price", sa.Float(), server_default="0", nullable=False))
    op.execute(
        sa.text(
            "UPDATE demo_locations SET "
            "capacity = COALESCE((SELECT MAX(capacity) FROM demo_resources r WHERE r.location_id = demo_locations.id), "
            ":default_capacity), "
            "price = COALESCE((SELECT MIN(price) FROM demo_resources r WHERE r.location_id = demo_locations.id), 0)"
        ).bindparams(default_capacity=4)
    )

    # 2. Rezerwacje wskazują lokal zamiast pokoju (identyfikatory rezerwacji zostają).
    _create_bookings_table("demo_bookings_new", "demo_locations", "location_id")
    op.execute(
        sa.text(
            "INSERT INTO demo_bookings_new (id, location_id, guest_name, check_in, check_out, call_id) "
            "SELECT b.id, r.location_id, b.guest_name, b.check_in, b.check_out, b.call_id "
            "FROM demo_bookings b JOIN demo_resources r ON r.id = b.resource_id"
        )
    )
    op.drop_index("ix_demo_bookings_call_id", table_name="demo_bookings")
    op.drop_index("ix_demo_bookings_resource_id", table_name="demo_bookings")
    op.drop_table("demo_bookings")
    op.rename_table("demo_bookings_new", "demo_bookings")
    op.create_index("ix_demo_bookings_location_id", "demo_bookings", ["location_id"])
    op.create_index("ix_demo_bookings_call_id", "demo_bookings", ["call_id"])

    # 3. W wersji pokazowej nie ma pokoi.
    op.drop_index("ix_demo_resources_location_id", table_name="demo_resources")
    op.drop_table("demo_resources")


def downgrade() -> None:
    """Downgrade schema."""
    op.create_table(
        "demo_resources",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("location_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("capacity", sa.Integer(), server_default="2", nullable=False),
        sa.Column("price", sa.Float(), server_default="0", nullable=False),
        sa.Column("description", sa.String(length=500), server_default="", nullable=False),
        sa.ForeignKeyConstraint(["location_id"], ["demo_locations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_demo_resources_location_id", "demo_resources", ["location_id"])
    # Jeden „pokój” na lokal, z ceną i pojemnością lokalu - identyfikator taki sam jak lokalu.
    op.execute(
        sa.text(
            "INSERT INTO demo_resources (id, location_id, name, capacity, price, description) "
            "SELECT id, id, :name, capacity, price, '' FROM demo_locations"
        ).bindparams(name="Lokal")
    )

    _create_bookings_table("demo_bookings_old", "demo_resources", "resource_id")
    op.execute(
        sa.text(
            "INSERT INTO demo_bookings_old (id, resource_id, guest_name, check_in, check_out, call_id) "
            "SELECT id, location_id, guest_name, check_in, check_out, call_id FROM demo_bookings"
        )
    )
    op.drop_index("ix_demo_bookings_call_id", table_name="demo_bookings")
    op.drop_index("ix_demo_bookings_location_id", table_name="demo_bookings")
    op.drop_table("demo_bookings")
    op.rename_table("demo_bookings_old", "demo_bookings")
    op.create_index("ix_demo_bookings_resource_id", "demo_bookings", ["resource_id"])
    op.create_index("ix_demo_bookings_call_id", "demo_bookings", ["call_id"])

    with op.batch_alter_table("demo_locations") as batch_op:
        batch_op.drop_column("price")
        batch_op.drop_column("capacity")
