"""Środowisko pokazowe: konta demo z jednym asystentem, jednym lokalem i kalendarzem.

Izolacja: osobne tabele (demo_*), osobne API (/api/demo) i osobne sesje (demo_sessions). Konta zakłada wyłącznie
administrator systemu (/api/system/demo-accounts), żyją DEMO_LIFETIME_DAYS dni, po czym są usuwane z danymi.
W wersji pokazowej nie ma pokoi - rezerwuje się cały lokal (w danym terminie najwyżej jedna rezerwacja).
"""

import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as DbSession

from app.core.auth import demo_account_out
from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.core.roles import is_reserved_email
from app.core.security import hash_password
from app.core.voice.intro_check import ensure_compliant_intro
from app.core.voice.prompt import DEFAULT_CALL_INTRO_NO_RECORDING
from app.models import DemoAccount, DemoAssistant, DemoBooking, DemoLocation, User
from app.schemas import (
    DEMO_MAX_BOOKINGS,
    DEMO_MAX_NIGHTS,
    DemoAccountAdminOut,
    DemoAccountCreate,
    DemoAccountPreviewOut,
    DemoAssistantUpdate,
    DemoBookingOut,
    DemoBookingWrite,
    DemoLocationUpdate,
)

DEMO_LIFETIME_DAYS = 7
# Jedyny dostępny głos asystenta (także w wersji docelowej).
DEMO_VOICE = "Wojciech"


def _now() -> datetime.datetime:
    # W bazie czasy UTC bez strefy (jak w pozostałych tabelach).
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _utc(value: datetime.datetime) -> datetime.datetime:
    return value.replace(tzinfo=datetime.timezone.utc)


def purge_expired_demo_accounts(db: DbSession) -> int:
    """Usuwa wygasłe konta pokazowe razem z ich danymi (kaskada kluczy obcych). Wywoływane przy starcie API
    i przy każdym otwarciu listy kont w panelu administratora."""
    result = db.execute(delete(DemoAccount).where(DemoAccount.expires_at < _now()))
    db.commit()
    return result.rowcount or 0


# --- Dane startowe konta pokazowego ---

# (gość, przyjazd za ile dni, wyjazd za ile dni) - terminy się nie nakładają, bo rezerwuje się cały lokal.
DEMO_GUESTS = [("Anna Nowak", 1, 3), ("Piotr Zieliński", 4, 6), ("Marta Kowalska", 9, 12)]


def _seed(db: DbSession, account: DemoAccount) -> None:
    db.add(
        DemoAssistant(
            account_id=account.id,
            name="Recepcja",
            voice=DEMO_VOICE,
            greeting=DEFAULT_CALL_INTRO_NO_RECORDING,
            traits="Uprzejma i konkretna. Odpowiada na pytania o lokal i przyjmuje rezerwacje.",
        )
    )
    location = DemoLocation(
        account_id=account.id,
        name="Apartament Pokazowy",
        address="ul. Floriańska 1, 31-019 Kraków",
        description="Kameralny apartament w centrum miasta.",
        latitude=50.0627,
        longitude=19.9394,
        capacity=4,
        price=320.0,
    )
    db.add(location)
    db.flush()
    today = datetime.date.today()
    for guest, start, end in DEMO_GUESTS:
        db.add(
            DemoBooking(
                location_id=location.id,
                guest_name=guest,
                check_in=today + datetime.timedelta(days=start),
                check_out=today + datetime.timedelta(days=end),
            )
        )


# --- Panel administratora systemu ---


def _admin_out(account: DemoAccount, creator: str | None) -> DemoAccountAdminOut:
    return DemoAccountAdminOut(
        id=account.id,
        email=account.email,
        label=account.label,
        created_at=_utc(account.created_at),
        expires_at=_utc(account.expires_at),
        created_by=creator,
    )


def list_demo_accounts(db: DbSession):
    purge_expired_demo_accounts(db)
    rows = db.execute(
        select(DemoAccount, User.email)
        .outerjoin(User, DemoAccount.created_by_id == User.id)
        .order_by(DemoAccount.expires_at)
    ).all()
    return [_admin_out(account, creator) for account, creator in rows]


def create_demo_account(db: DbSession, current_admin: User, payload: DemoAccountCreate):
    email = payload.email.lower()
    # Adres nie może kolidować z kontem systemu - logowanie sprawdza najpierw zwykłych użytkowników.
    if is_reserved_email(email) or db.scalar(select(User.id).where(func.lower(User.email) == email)) or db.scalar(
        select(DemoAccount.id).where(func.lower(DemoAccount.email) == email)
    ):
        raise ConflictError("Email already registered")

    account = DemoAccount(
        email=email,
        label=payload.label.strip(),
        hashed_password=hash_password(payload.password),
        created_by_id=current_admin.id,
        created_at=_now(),
        expires_at=_now() + datetime.timedelta(days=DEMO_LIFETIME_DAYS),
    )
    db.add(account)
    db.flush()
    _seed(db, account)
    db.commit()
    return _admin_out(account, current_admin.email)


def preview_demo_account(db: DbSession, account_id: int):
    """Podgląd konta pokazowego (tylko do odczytu): asystent, lokal i rezerwacje."""
    row = db.execute(
        select(DemoAccount, User.email)
        .outerjoin(User, DemoAccount.created_by_id == User.id)
        .where(DemoAccount.id == account_id, DemoAccount.expires_at >= _now())
    ).first()
    if not row:
        raise NotFoundError("Demo account not found")
    account, creator = row
    return DemoAccountPreviewOut(
        account=_admin_out(account, creator),
        assistant=db.scalar(select(DemoAssistant).where(DemoAssistant.account_id == account.id)),
        location=db.scalar(select(DemoLocation).where(DemoLocation.account_id == account.id)),
        bookings=_bookings(db, account),
    )


def delete_demo_account(db: DbSession, account_id: int) -> None:
    account = db.get(DemoAccount, account_id)
    if not account:
        raise NotFoundError("Demo account not found")
    db.delete(account)
    db.commit()


# --- Środowisko pokazowe ---


def _location(db: DbSession, account: DemoAccount) -> DemoLocation:
    location = db.scalar(select(DemoLocation).where(DemoLocation.account_id == account.id))
    if not location:
        raise NotFoundError("Location not found")
    return location


def get_demo_assistant(db: DbSession, account: DemoAccount):
    assistant = db.scalar(select(DemoAssistant).where(DemoAssistant.account_id == account.id))
    if not assistant:
        raise NotFoundError("Assistant not found")
    return assistant


def update_demo_assistant(db: DbSession, account: DemoAccount, payload: DemoAssistantUpdate):
    assistant = db.scalar(select(DemoAssistant).where(DemoAssistant.account_id == account.id))
    if not assistant:
        raise NotFoundError("Assistant not found")
    # Jak w systemie (call_settings): zmienione powitanie musi mówić o wirtualnym asystencie. Demo nie nagrywa rozmów.
    if payload.greeting not in (assistant.greeting, DEFAULT_CALL_INTRO_NO_RECORDING):
        ensure_compliant_intro(payload.greeting, record_calls=False)
    for field, value in payload.model_dump().items():
        setattr(assistant, field, value)
    assistant.voice = DEMO_VOICE
    db.commit()
    db.refresh(assistant)
    return assistant


def complete_demo_setup(db: DbSession, account: DemoAccount):
    """Koniec konfiguracji po pierwszym logowaniu - kolejne logowania trafiają prosto do wersji pokazowej."""
    if account.configured_at is None:
        account.configured_at = _now()
        db.commit()
    return demo_account_out(account)


def get_demo_location(db: DbSession, account: DemoAccount):
    return _location(db, account)


def update_demo_location(db: DbSession, account: DemoAccount, payload: DemoLocationUpdate):
    location = _location(db, account)
    for field, value in payload.model_dump().items():
        setattr(location, field, value)
    db.commit()
    db.refresh(location)
    return location


def _bookings(db: DbSession, account: DemoAccount, booking_id: int | None = None) -> list[DemoBookingOut]:
    query = (
        select(DemoBooking)
        .join(DemoLocation, DemoBooking.location_id == DemoLocation.id)
        .where(DemoLocation.account_id == account.id)
        .order_by(DemoBooking.check_in)
    )
    if booking_id is not None:
        query = query.where(DemoBooking.id == booking_id)
    return [
        DemoBookingOut(
            id=booking.id,
            guest_name=booking.guest_name,
            check_in=booking.check_in,
            check_out=booking.check_out,
            from_call=booking.call_id is not None,
        )
        for booking in db.scalars(query)
    ]


def count_bookings(db: DbSession, location_id: int) -> int:
    return db.scalar(select(func.count(DemoBooking.id)).where(DemoBooking.location_id == location_id)) or 0


def overlapping_booking(location_id: int, check_in: datetime.date, check_out: datetime.date):
    """Zapytanie o rezerwację lokalu nakładającą się na pobyt (wyjazd i przyjazd tego samego dnia się nie nakładają)."""
    return select(DemoBooking.id).where(
        DemoBooking.location_id == location_id,
        DemoBooking.check_in < check_out,
        DemoBooking.check_out > check_in,
    )


def list_demo_bookings(db: DbSession, account: DemoAccount):
    return _bookings(db, account)


def create_demo_booking(db: DbSession, account: DemoAccount, payload: DemoBookingWrite):
    location = _location(db, account)
    nights = (payload.check_out - payload.check_in).days
    if nights < 1 or nights > DEMO_MAX_NIGHTS:
        raise InvalidInputError("Invalid stay length")
    if count_bookings(db, location.id) >= DEMO_MAX_BOOKINGS:
        raise ConflictError("Too many bookings")
    if db.scalar(overlapping_booking(location.id, payload.check_in, payload.check_out).limit(1)):
        raise ConflictError("Location is already booked in this period")
    booking = DemoBooking(
        location_id=location.id,
        guest_name=payload.guest_name,
        check_in=payload.check_in,
        check_out=payload.check_out,
    )
    db.add(booking)
    db.commit()
    return _bookings(db, account, booking.id)[0]


def delete_demo_booking(db: DbSession, account: DemoAccount, booking_id: int) -> None:
    booking = db.scalar(
        select(DemoBooking)
        .join(DemoLocation, DemoBooking.location_id == DemoLocation.id)
        .where(DemoBooking.id == booking_id, DemoLocation.account_id == account.id)
    )
    if not booking:
        raise NotFoundError("Booking not found")
    db.delete(booking)
    db.commit()
