"""Panel administratora systemu: przegląd wszystkich kont i zużycia minut (tylko do odczytu).

Zarządzanie kontami pokazowymi jest w app/demo.py (/api/system/demo-accounts).
"""

import datetime

from fastapi import APIRouter, Depends
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as DbSession

from app.auth import get_current_system_admin
from app.config import settings
from app.database import get_db
from app.models import AccountModule, Assistant, Booking, Call, ClientUsage, DemoAccount, Location, Resource, User
from app.models import Session as SessionModel
from app.modules import load_workspace
from app.roles import ADMINISTRATOR, CLIENT, MANAGER_ROLES, ROOM_CLEANER, SYSTEM_ADMIN, SYSTEM_ADMIN_EMAIL
from app.schemas import SystemOverviewOut, SystemUserOut
from app.security import hash_password, verify_password

router = APIRouter(prefix="/api/system", tags=["system"], dependencies=[Depends(get_current_system_admin)])

MIN_SYSTEM_ADMIN_PASSWORD_LENGTH = 12


def ensure_system_admin(db: DbSession) -> None:
    """Zakłada (albo naprawia) stałe konto administratora systemu - wywoływane przy starcie serwera.

    Hasło pochodzi z SYSTEM_ADMIN_PASSWORD; jego zmiana w ustawieniach podmienia hasło przy następnym
    starcie i wylogowuje to konto ze wszystkich urządzeń.
    """
    password = settings.system_admin_password
    if not password:
        return
    if len(password) < MIN_SYSTEM_ADMIN_PASSWORD_LENGTH:
        raise RuntimeError(f"SYSTEM_ADMIN_PASSWORD musi mieć co najmniej {MIN_SYSTEM_ADMIN_PASSWORD_LENGTH} znaków.")

    user = db.scalar(select(User).where(func.lower(User.email) == SYSTEM_ADMIN_EMAIL))
    if not user:
        db.add(
            User(
                email=SYSTEM_ADMIN_EMAIL,
                full_name="Administrator systemu",
                hashed_password=hash_password(password),
                role=SYSTEM_ADMIN,
            )
        )
        db.commit()
        return

    if user.role == SYSTEM_ADMIN and verify_password(password, user.hashed_password):
        return
    user.role = SYSTEM_ADMIN
    user.employer_id = None
    user.hashed_password = hash_password(password)
    # Zmienione hasło albo przejęte wcześniej konto - stare sesje przestają działać.
    db.execute(delete(SessionModel).where(SessionModel.user_id == user.id))
    db.commit()


def _utc(value: datetime.datetime | None) -> datetime.datetime | None:
    return value.replace(tzinfo=datetime.timezone.utc) if value else None


def _count_by_user(db: DbSession, query) -> dict[int, int]:
    return {user_id: count for user_id, count in db.execute(query).all()}


@router.get("/overview", response_model=SystemOverviewOut)
def get_overview(db: DbSession = Depends(get_db)):
    roles = dict(db.execute(select(User.role, func.count(User.id)).group_by(User.role)).all())
    minutes_used, minutes_included = db.execute(
        select(func.coalesce(func.sum(ClientUsage.minutes_used), 0), func.coalesce(func.sum(ClientUsage.minutes_included), 0))
    ).one()
    month_ago = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - datetime.timedelta(days=30)
    return SystemOverviewOut(
        clients=roles.get(CLIENT, 0),
        administrators=roles.get(ADMINISTRATOR, 0),
        room_cleaners=roles.get(ROOM_CLEANER, 0),
        configured_accounts=db.scalar(select(func.count(func.distinct(AccountModule.user_id)))) or 0,
        demo_accounts=db.scalar(
            select(func.count(DemoAccount.id)).where(
                DemoAccount.expires_at >= datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
            )
        )
        or 0,
        minutes_used=minutes_used,
        minutes_included=minutes_included,
        calls_total=db.scalar(select(func.count(Call.id))) or 0,
        calls_last_30_days=db.scalar(select(func.count(Call.id)).where(Call.started_at >= month_ago)) or 0,
        bookings_total=db.scalar(select(func.count(Booking.id))) or 0,
    )


@router.get("/users", response_model=list[SystemUserOut])
def list_users(db: DbSession = Depends(get_db)):
    users = db.scalars(select(User).where(User.role != SYSTEM_ADMIN).order_by(User.id)).all()

    usage = {row.user_id: row for row in db.scalars(select(ClientUsage))}
    assistants = _count_by_user(db, select(Assistant.user_id, func.count(Assistant.id)).group_by(Assistant.user_id))
    active_assistants = _count_by_user(
        db,
        select(Assistant.user_id, func.count(Assistant.id))
        .where(Assistant.status != "offline")
        .group_by(Assistant.user_id),
    )
    locations = _count_by_user(db, select(Location.user_id, func.count(Location.id)).group_by(Location.user_id))
    bookings = _count_by_user(
        db,
        select(Location.user_id, func.count(Booking.id))
        .join(Resource, Booking.resource_id == Resource.id)
        .join(Location, Resource.location_id == Location.id)
        .group_by(Location.user_id),
    )
    calls = {
        user_id: (count, last)
        for user_id, count, last in db.execute(
            select(Call.user_id, func.count(Call.id), func.max(Call.started_at)).group_by(Call.user_id)
        ).all()
    }
    configured = set(db.scalars(select(AccountModule.user_id).distinct()))

    rows = []
    for user in users:
        is_manager = user.role in MANAGER_ROLES
        workspace = load_workspace(db, user.id) if is_manager else None
        user_usage = usage.get(user.id)
        call_count, last_call = calls.get(user.id, (0, None))
        rows.append(
            SystemUserOut(
                id=user.id,
                email=user.email,
                full_name=user.full_name,
                role=user.role,
                created_at=_utc(user.created_at),
                venue_type=workspace.venue_type if workspace else None,
                configured=user.id in configured,
                assistants=assistants.get(user.id, 0),
                active_assistants=active_assistants.get(user.id, 0),
                locations=locations.get(user.id, 0),
                bookings=bookings.get(user.id, 0),
                calls=call_count,
                last_call_at=_utc(last_call),
                minutes_used=user_usage.minutes_used if user_usage else 0,
                # Pula minut wynika z konfiguratora (1 asystent = 500 min); bez wpisu w client_usage - 0.
                minutes_included=user_usage.minutes_included if user_usage else 0,
            )
        )
    return rows
