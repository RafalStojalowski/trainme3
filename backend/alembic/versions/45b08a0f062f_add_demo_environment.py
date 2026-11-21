"""add demo environment

Revision ID: 45b08a0f062f
Revises: e7a9c1d3f5b8
Create Date: 2026-11-21 03:03:02.958788

Osobne tabele dla kont pokazowych - bez powiązań z danymi systemu (poza informacją, który administrator
utworzył konto).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '45b08a0f062f'
down_revision: Union[str, Sequence[str], None] = 'e7a9c1d3f5b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "demo_accounts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("label", sa.String(length=120), server_default="", nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_demo_accounts_email", "demo_accounts", ["email"], unique=True)
    op.create_table(
        "demo_sessions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["demo_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_demo_sessions_token_hash", "demo_sessions", ["token_hash"], unique=True)
    op.create_table(
        "demo_assistants",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("voice", sa.String(length=255), nullable=False),
        sa.Column("greeting", sa.String(length=500), server_default="", nullable=False),
        sa.Column("traits", sa.String(length=2000), server_default="", nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["demo_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", name="uq_demo_assistants_account_id"),
    )
    op.create_table(
        "demo_locations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("address", sa.String(length=255), server_default="", nullable=False),
        sa.Column("description", sa.String(length=500), server_default="", nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["demo_accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("account_id", name="uq_demo_locations_account_id"),
    )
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
    op.create_table(
        "demo_bookings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("resource_id", sa.Integer(), nullable=False),
        sa.Column("guest_name", sa.String(length=255), nullable=False),
        sa.Column("check_in", sa.Date(), nullable=False),
        sa.Column("check_out", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(["resource_id"], ["demo_resources.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_demo_bookings_resource_id", "demo_bookings", ["resource_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_demo_bookings_resource_id", table_name="demo_bookings")
    op.drop_table("demo_bookings")
    op.drop_index("ix_demo_resources_location_id", table_name="demo_resources")
    op.drop_table("demo_resources")
    op.drop_table("demo_locations")
    op.drop_table("demo_assistants")
    op.drop_index("ix_demo_sessions_token_hash", table_name="demo_sessions")
    op.drop_table("demo_sessions")
    op.drop_index("ix_demo_accounts_email", table_name="demo_accounts")
    op.drop_table("demo_accounts")
