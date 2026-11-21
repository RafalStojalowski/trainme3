"""Środowisko pokazowe: konta demo z jednym asystentem, jednym lokalem i kalendarzem.

Izolacja: osobne tabele (demo_*), osobne API (/api/demo) i osobne sesje (demo_sessions). Konta zakłada wyłącznie
administrator systemu (/api/system/demo-accounts), żyją DEMO_LIFETIME_DAYS dni, po czym są usuwane z danymi.
W wersji pokazowej nie ma pokoi - rezerwuje się cały lokal (w danym terminie najwyżej jedna rezerwacja).
"""

import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session as DbSession

from app.auth import demo_account_out, get_current_demo_account, get_current_system_admin
from app.database import get_db
from app.models import DemoAccount, DemoAssistant, DemoBooking, DemoLocation, User
from app.roles import is_reserved_email
from app.schemas import (
    DEMO_MAX_BOOKINGS,
    DEMO_MAX_NIGHTS,
    DemoAccountAdminOut,
    DemoAccountCreate,
    DemoAccountOut,
    DemoAccountPreviewOut,
    DemoAssistantOut,
    DemoAssistantUpdate,
    DemoBookingOut,
    DemoBookingWrite,
    DemoLocationOut,
    DemoLocationUpdate,
    PathId,
)
from app.security import hash_password

DEMO_LIFETIME_DAYS = 7
# Jedyny dostępny głos asystenta (także w wersji docelowej).
DEMO_VOICE = "Wojciech"

router = APIRouter(prefix="/api/demo", tags=["demo"])
admin_router = APIRouter(
    prefix="/api/system/demo-accounts", tags=["demo-admin"], dependencies=[Depends(get_current_system_admin)]
)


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
            greeting="W czym mogę pomóc?",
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


@admin_router.get("", response_model=list[DemoAccountAdminOut])
def list_demo_accounts(db: DbSession = Depends(get_db)):
    purge_expired_demo_accounts(db)
    rows = db.execute(
        select(DemoAccount, User.email)
        .outerjoin(User, DemoAccount.created_by_id == User.id)
        .order_by(DemoAccount.expires_at)
    ).all()
    return [_admin_out(account, creator) for account, creator in rows]


@admin_router.post("", response_model=DemoAccountAdminOut, status_code=status.HTTP_201_CREATED)
def create_demo_account(
    payload: DemoAccountCreate,
    current_admin: User = Depends(get_current_system_admin),
    db: DbSession = Depends(get_db),
):
    email = payload.email.lower()
    # Adres nie może kolidować z kontem systemu - logowanie sprawdza najpierw zwykłych użytkowników.
    if is_reserved_email(email) or db.scalar(select(User.id).where(func.lower(User.email) == email)) or db.scalar(
        select(DemoAccount.id).where(func.lower(DemoAccount.email) == email)
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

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


@admin_router.get("/{account_id}", response_model=DemoAccountPreviewOut)
def preview_demo_account(account_id: PathId, db: DbSession = Depends(get_db)):
    """Podgląd konta pokazowego (tylko do odczytu): asystent, lokal i rezerwacje."""
    row = db.execute(
        select(DemoAccount, User.email)
        .outerjoin(User, DemoAccount.created_by_id == User.id)
        .where(DemoAccount.id == account_id, DemoAccount.expires_at >= _now())
    ).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demo account not found")
    account, creator = row
    return DemoAccountPreviewOut(
        account=_admin_out(account, creator),
        assistant=db.scalar(select(DemoAssistant).where(DemoAssistant.account_id == account.id)),
        location=db.scalar(select(DemoLocation).where(DemoLocation.account_id == account.id)),
        bookings=_bookings(db, account),
    )


@admin_router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_demo_account(account_id: PathId, db: DbSession = Depends(get_db)):
    account = db.get(DemoAccount, account_id)
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demo account not found")
    db.delete(account)
    db.commit()


# --- Środowisko pokazowe ---


def _location(db: DbSession, account: DemoAccount) -> DemoLocation:
    location = db.scalar(select(DemoLocation).where(DemoLocation.account_id == account.id))
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")
    return location


@router.get("/me", response_model=DemoAccountOut)
def demo_me(account: DemoAccount = Depends(get_current_demo_account)):
    return demo_account_out(account)


@router.get("/assistant", response_model=DemoAssistantOut)
def get_demo_assistant(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    assistant = db.scalar(select(DemoAssistant).where(DemoAssistant.account_id == account.id))
    if not assistant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assistant not found")
    return assistant


@router.put("/assistant", response_model=DemoAssistantOut)
def update_demo_assistant(
    payload: DemoAssistantUpdate,
    account: DemoAccount = Depends(get_current_demo_account),
    db: DbSession = Depends(get_db),
):
    assistant = db.scalar(select(DemoAssistant).where(DemoAssistant.account_id == account.id))
    if not assistant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assistant not found")
    for field, value in payload.model_dump().items():
        setattr(assistant, field, value)
    assistant.voice = DEMO_VOICE
    db.commit()
    db.refresh(assistant)
    return assistant


@router.post("/setup/complete", response_model=DemoAccountOut)
def complete_demo_setup(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    """Koniec konfiguracji po pierwszym logowaniu - kolejne logowania trafiają prosto do wersji pokazowej."""
    if account.configured_at is None:
        account.configured_at = _now()
        db.commit()
    return demo_account_out(account)


@router.get("/location", response_model=DemoLocationOut)
def get_demo_location(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    return _location(db, account)


@router.put("/location", response_model=DemoLocationOut)
def update_demo_location(
    payload: DemoLocationUpdate,
    account: DemoAccount = Depends(get_current_demo_account),
    db: DbSession = Depends(get_db),
):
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


@router.get("/bookings", response_model=list[DemoBookingOut])
def list_demo_bookings(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    return _bookings(db, account)


@router.post("/bookings", response_model=DemoBookingOut, status_code=status.HTTP_201_CREATED)
def create_demo_booking(
    payload: DemoBookingWrite,
    account: DemoAccount = Depends(get_current_demo_account),
    db: DbSession = Depends(get_db),
):
    location = _location(db, account)
    nights = (payload.check_out - payload.check_in).days
    if nights < 1 or nights > DEMO_MAX_NIGHTS:
        raise HTTPException(status_code=422, detail="Invalid stay length")
    if count_bookings(db, location.id) >= DEMO_MAX_BOOKINGS:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Too many bookings")
    if db.scalar(overlapping_booking(location.id, payload.check_in, payload.check_out).limit(1)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Location is already booked in this period")
    booking = DemoBooking(
        location_id=location.id,
        guest_name=payload.guest_name,
        check_in=payload.check_in,
        check_out=payload.check_out,
    )
    db.add(booking)
    db.commit()
    return _bookings(db, account, booking.id)[0]


@router.delete("/bookings/{booking_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_demo_booking(
    booking_id: PathId,
    account: DemoAccount = Depends(get_current_demo_account),
    db: DbSession = Depends(get_db),
):
    booking = db.scalar(
        select(DemoBooking)
        .join(DemoLocation, DemoBooking.location_id == DemoLocation.id)
        .where(DemoBooking.id == booking_id, DemoLocation.account_id == account.id)
    )
    if not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    db.delete(booking)
    db.commit()
