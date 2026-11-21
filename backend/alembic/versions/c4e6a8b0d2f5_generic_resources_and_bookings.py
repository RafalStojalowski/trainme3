"""generic resources and bookings (rooms -> resources, reservations -> bookings)

Revision ID: c4e6a8b0d2f5
Revises: b3d5f7a9c1e4
Create Date: 2026-11-21 16:00:00.000000

Pokoje stają się ogólnymi zasobami (pokój / stolik / stanowisko / specjalista), a rezerwacje dostają
przedział czasu start_at-end_at zamiast samych dat. Pobyt hotelowy: przyjazd 15:00, wyjazd 11:00.
Identyfikatory wierszy zostają, więc powiązania z rozmowami, asystentami i dziennikiem sprzątania nie zmieniają się.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4e6a8b0d2f5'
down_revision: Union[str, Sequence[str], None] = 'b3d5f7a9c1e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Format zapisu DateTime przez SQLAlchemy w SQLite - porównania tekstowe w zapytaniach muszą się zgadzać.
DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S.000000"
CHECK_IN_OFFSET = "+15 hours"
CHECK_OUT_OFFSET = "+11 hours"


def _create_resources() -> None:
    op.create_table(
        "resources",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("location_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("capacity", sa.Integer(), server_default="2", nullable=False),
        sa.Column("price", sa.Float(), server_default="0", nullable=False),
        sa.Column("description", sa.String(length=500), server_default="", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="1", nullable=False),
        sa.Column("manual_dirty_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["location_id"], ["locations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_resources_location_id", "resources", ["location_id"])


def _create_bookings() -> None:
    op.create_table(
        "bookings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("resource_id", sa.Integer(), nullable=False),
        sa.Column("guest_name", sa.String(length=255), nullable=False),
        sa.Column("start_at", sa.DateTime(), nullable=False),
        sa.Column("end_at", sa.DateTime(), nullable=False),
        sa.Column("party_size", sa.Integer(), nullable=True),
        sa.Column("assistant_id", sa.Integer(), nullable=True),
        sa.Column("guest_phone", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="confirmed", nullable=False),
        sa.Column("call_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["resource_id"], ["resources.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assistant_id"], ["assistants.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["call_id"], ["calls.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bookings_call_id", "bookings", ["call_id"])
    op.create_index("ix_bookings_resource_start", "bookings", ["resource_id", "start_at"])


def _recreate_room_cleanings(target_table: str) -> None:
    """Dziennik sprzątania z kluczem obcym do nowej (lub dawnej) tabeli pokoi - SQLite nie zmienia FK w miejscu."""
    op.create_table(
        "room_cleanings_new",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("cleaned_by_id", sa.Integer(), nullable=True),
        sa.Column("cleaned_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["room_id"], [f"{target_table}.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cleaned_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(
        sa.text(
            "INSERT INTO room_cleanings_new (id, room_id, cleaned_by_id, cleaned_at) "
            "SELECT id, room_id, cleaned_by_id, cleaned_at FROM room_cleanings"
        )
    )
    op.drop_index("ix_room_cleanings_room_id", table_name="room_cleanings")
    op.drop_table("room_cleanings")
    op.rename_table("room_cleanings_new", "room_cleanings")
    op.create_index("ix_room_cleanings_room_id", "room_cleanings", ["room_id"])


def upgrade() -> None:
    """Upgrade schema."""
    _create_resources()
    op.execute(
        sa.text(
            "INSERT INTO resources (id, location_id, name, capacity, price, description, is_active, manual_dirty_at) "
            "SELECT id, location_id, name, capacity, price_per_night, amenities, is_active, manual_dirty_at FROM rooms"
        )
    )

    _create_bookings()
    op.execute(
        sa.text(
            "INSERT INTO bookings (id, resource_id, guest_name, start_at, end_at, party_size, assistant_id, "
            "guest_phone, status, call_id) "
            "SELECT id, room_id, guest_name, strftime(:fmt, check_in, :check_in_offset), "
            "strftime(:fmt, check_out, :check_out_offset), NULL, assistant_id, guest_phone, status, call_id "
            "FROM reservations"
        ).bindparams(fmt=DATETIME_FORMAT, check_in_offset=CHECK_IN_OFFSET, check_out_offset=CHECK_OUT_OFFSET)
    )
    # Stara kolumna call_id nie miała klucza obcego - zerujemy wskazania na nieistniejące rozmowy.
    op.execute(
        sa.text(
            "UPDATE bookings SET call_id = NULL "
            "WHERE call_id IS NOT NULL AND call_id NOT IN (SELECT id FROM calls)"
        )
    )

    # Najpierw przepinamy dziennik sprzątania, dopiero potem usuwamy stare tabele - żaden klucz obcy
    # nie wskazuje już na rooms, więc usunięcie nie może niczego skasować kaskadowo.
    _recreate_room_cleanings("resources")
    op.drop_index("ix_reservations_call_id", table_name="reservations")
    op.drop_table("reservations")
    op.drop_table("rooms")


def downgrade() -> None:
    """Downgrade schema."""
    op.create_table(
        "rooms",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("location_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("capacity", sa.Integer(), server_default="2", nullable=False),
        sa.Column("price_per_night", sa.Float(), server_default="0", nullable=False),
        sa.Column("amenities", sa.String(length=500), server_default="", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="1", nullable=False),
        sa.Column("manual_dirty_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["location_id"], ["locations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(
        sa.text(
            "INSERT INTO rooms (id, location_id, name, capacity, price_per_night, amenities, is_active, manual_dirty_at) "
            "SELECT id, location_id, name, capacity, price, description, is_active, manual_dirty_at FROM resources"
        )
    )
    op.create_table(
        "reservations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("guest_name", sa.String(length=255), nullable=False),
        sa.Column("check_in", sa.Date(), nullable=False),
        sa.Column("check_out", sa.Date(), nullable=False),
        sa.Column("assistant_id", sa.Integer(), nullable=True),
        sa.Column("guest_phone", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="confirmed", nullable=False),
        sa.Column("call_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["assistant_id"], ["assistants.id"], name="fk_reservations_assistant_id_assistants", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(
        sa.text(
            "INSERT INTO reservations (id, room_id, guest_name, check_in, check_out, assistant_id, guest_phone, "
            "status, call_id) "
            "SELECT id, resource_id, guest_name, date(start_at), date(end_at), assistant_id, guest_phone, status, call_id "
            "FROM bookings"
        )
    )
    op.create_index("ix_reservations_call_id", "reservations", ["call_id"])

    _recreate_room_cleanings("rooms")
    op.drop_index("ix_bookings_resource_start", table_name="bookings")
    op.drop_index("ix_bookings_call_id", table_name="bookings")
    op.drop_table("bookings")
    op.drop_index("ix_resources_location_id", table_name="resources")
    op.drop_table("resources")
