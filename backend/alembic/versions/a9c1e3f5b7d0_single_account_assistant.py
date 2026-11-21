"""single account assistant with fixed voice

Asystent jest jeden na konto - liczba asystentów z konfiguratora wyznacza tylko pulę minut.
Dodatkowych asystentów łączymy z pierwszym: rozmowy i rezerwacje przepinamy, minuty sumujemy,
numer telefonu przenosimy (jeśli pierwszy go nie ma). Głos to zawsze „Wojciech”.

Revision ID: a9c1e3f5b7d0
Revises: f1a3c5e7b9d2
Create Date: 2026-11-21 23:30:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "a9c1e3f5b7d0"
down_revision: Union[str, Sequence[str], None] = "f1a3c5e7b9d2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(
        sa.text("SELECT id, user_id, status, phone_number, minutes_used FROM assistants ORDER BY user_id, id")
    ).all()

    by_user: dict[int, list] = {}
    for row in rows:
        by_user.setdefault(row.user_id, []).append(row)

    for assistants in by_user.values():
        primary, others = assistants[0], assistants[1:]
        if not others:
            continue
        other_ids = [row.id for row in others]
        phone = primary.phone_number or next((row.phone_number for row in others if row.phone_number), None)
        any_active = any(row.status != "offline" for row in assistants)

        for other_id in other_ids:
            params = {"primary": primary.id, "other": other_id}
            conn.execute(sa.text("UPDATE calls SET assistant_id = :primary WHERE assistant_id = :other"), params)
            conn.execute(sa.text("UPDATE bookings SET assistant_id = :primary WHERE assistant_id = :other"), params)
            # Numer jest unikalny - zwalniamy go, zanim trafi do pierwszego asystenta.
            conn.execute(sa.text("UPDATE assistants SET phone_number = NULL WHERE id = :other"), params)

        conn.execute(
            sa.text(
                "UPDATE assistants SET phone_number = :phone, minutes_used = :minutes, status = :status WHERE id = :primary"
            ),
            {
                "phone": phone,
                "minutes": sum(row.minutes_used for row in assistants),
                "status": "active" if any_active else "offline",
                "primary": primary.id,
            },
        )
        for other_id in other_ids:
            conn.execute(sa.text("DELETE FROM assistants WHERE id = :other"), {"other": other_id})

    conn.execute(
        sa.text("UPDATE assistants SET name = :name, voice = :voice, voice_id = NULL"),
        {"name": "Wirtualny asystent", "voice": "Wojciech"},
    )
    # „Na rozmowie” nie jest już stanem asystenta - trwające rozmowy pokazuje /api/calls/live.
    conn.execute(sa.text("UPDATE assistants SET status = :active WHERE status = :in_call"), {"active": "active", "in_call": "in_call"})


def downgrade() -> None:
    # Połączenia asystentów nie da się cofnąć - schemat się nie zmienił, więc nic do zrobienia.
    pass
