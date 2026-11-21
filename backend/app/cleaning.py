import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.auth import get_current_cleaning_user
from app.database import get_db
from app.models import Booking, Location, Resource, RoomCleaning, User, cleaner_locations
from app.modules import CLEANING, require_module
from app.venue_types import ACCOMMODATION
from app.roles import ADMINISTRATOR, ROOM_CLEANER
from app.room_state import needs_cleaning as room_needs_cleaning
from app.schemas import CleaningEntryOut, CleaningRoomOut, CleaningScheduleItem, PathId

router = APIRouter(prefix="/api/cleaning", tags=["cleaning"], dependencies=[Depends(require_module(CLEANING))])

HISTORY_LIMIT = 200


def _owner_id(user: User) -> int | None:
    """Czyje obiekty widzi użytkownik: sprzątający - pracodawcy, administrator - własne."""
    return user.employer_id if user.role == ROOM_CLEANER else user.id


def _scope(user: User) -> list:
    """Warunki SQL zawężające zapytanie do obiektów, które użytkownik może sprzątać."""
    # Sprzątanie dotyczy wyłącznie noclegów - lokale innych typów (ukryte po zmianie typu) pomijamy.
    conditions = [Location.user_id == _owner_id(user), Location.venue_type == ACCOMMODATION]
    # Sprzątający przypisany tylko do wybranych budynków pracodawcy.
    if user.role == ROOM_CLEANER and not user.cleans_all_locations:
        conditions.append(
            Location.id.in_(
                select(cleaner_locations.c.location_id).where(cleaner_locations.c.cleaner_id == user.id)
            )
        )
    return conditions


def _as_utc(value: datetime.datetime) -> datetime.datetime:
    # W bazie czasy są zapisane jako UTC bez strefy; dopisujemy ją, by frontend pokazał czas lokalny.
    return value.replace(tzinfo=datetime.timezone.utc)


def _room_statuses(db: DbSession, user: User, room_id: int | None = None) -> list[CleaningRoomOut]:
    if _owner_id(user) is None:
        return []

    room_query = (
        select(Resource, Location)
        .join(Location, Resource.location_id == Location.id)
        .where(*_scope(user), Resource.is_active.is_(True), Resource.is_whole_location.is_(False))
        .order_by(Location.name, Resource.name)
    )
    if room_id is not None:
        room_query = room_query.where(Resource.id == room_id)
    rooms = db.execute(room_query).all()
    if not rooms:
        return []
    room_ids = [room.id for room, _ in rooms]

    stays: dict[int, list[tuple[datetime.date, datetime.date]]] = {}
    for stay_room_id, check_in, check_out in db.execute(
        select(Booking.resource_id, Booking.check_in, Booking.check_out).where(
            Booking.resource_id.in_(room_ids)
        )
    ):
        stays.setdefault(stay_room_id, []).append((check_in, check_out))

    # Ostatnie sprzątanie każdego pokoju (wraz z autorem).
    latest = (
        select(RoomCleaning.room_id, func.max(RoomCleaning.cleaned_at).label("cleaned_at"))
        .where(RoomCleaning.room_id.in_(room_ids))
        .group_by(RoomCleaning.room_id)
        .subquery()
    )
    last_cleanings = {
        cleaned_room_id: (cleaned_at, cleaner_name)
        for cleaned_room_id, cleaned_at, cleaner_name in db.execute(
            select(RoomCleaning.room_id, RoomCleaning.cleaned_at, User.full_name)
            .join(
                latest,
                (RoomCleaning.room_id == latest.c.room_id) & (RoomCleaning.cleaned_at == latest.c.cleaned_at),
            )
            .outerjoin(User, RoomCleaning.cleaned_by_id == User.id)
        )
    }

    today = datetime.date.today()
    result = []
    for room, location in rooms:
        room_stays = stays.get(room.id, [])
        last_checkout = max((out for _, out in room_stays if out <= today), default=None)
        next_check_in = min((start for start, _ in room_stays if start >= today), default=None)
        cleaned_at, cleaner_name = last_cleanings.get(room.id, (None, None))
        needs_cleaning = room_needs_cleaning(last_checkout, cleaned_at, room.manual_dirty_at)

        result.append(
            CleaningRoomOut(
                room_id=room.id,
                room_name=room.name,
                location_id=location.id,
                location_name=location.name,
                location_address=location.address,
                capacity=room.capacity,
                needs_cleaning=needs_cleaning,
                urgent=needs_cleaning and next_check_in == today,
                occupied=any(start < today < out for start, out in room_stays),
                last_checkout=last_checkout,
                next_check_in=next_check_in,
                last_cleaned_at=_as_utc(cleaned_at) if cleaned_at else None,
                last_cleaned_by=cleaner_name,
            )
        )
    return result


@router.get("/rooms", response_model=list[CleaningRoomOut])
def list_rooms(current_user: User = Depends(get_current_cleaning_user), db: DbSession = Depends(get_db)):
    return _room_statuses(db, current_user)


@router.post("/rooms/{room_id}/clean", response_model=CleaningRoomOut)
def mark_room_cleaned(
    room_id: PathId,
    current_user: User = Depends(get_current_cleaning_user),
    db: DbSession = Depends(get_db),
):
    statuses = _room_statuses(db, current_user, room_id)
    if not statuses:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room not found")
    if not statuses[0].needs_cleaning:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Room is already clean")

    db.add(RoomCleaning(room_id=room_id, cleaned_by_id=current_user.id))
    db.commit()
    return _room_statuses(db, current_user, room_id)[0]


@router.get("/history", response_model=list[CleaningEntryOut])
def list_history(current_user: User = Depends(get_current_cleaning_user), db: DbSession = Depends(get_db)):
    owner_id = _owner_id(current_user)
    if owner_id is None:
        return []

    query = (
        select(RoomCleaning, Resource.name, Location.name, User.full_name)
        .join(Resource, RoomCleaning.room_id == Resource.id)
        .join(Location, Resource.location_id == Location.id)
        .outerjoin(User, RoomCleaning.cleaned_by_id == User.id)
        .where(*_scope(current_user))
        .order_by(RoomCleaning.cleaned_at.desc())
        .limit(HISTORY_LIMIT)
    )
    # Sprzątający widzi własną pracę; administrator - całość w swoich obiektach.
    if current_user.role == ROOM_CLEANER:
        query = query.where(RoomCleaning.cleaned_by_id == current_user.id)
    rows = db.execute(query).all()

    latest_ids = set(
        db.scalars(
            select(func.max(RoomCleaning.id))
            .where(RoomCleaning.room_id.in_({entry.room_id for entry, *_ in rows}))
            .group_by(RoomCleaning.room_id)
        )
    )

    return [
        CleaningEntryOut(
            id=entry.id,
            room_id=entry.room_id,
            room_name=room_name,
            location_name=location_name,
            cleaned_at=_as_utc(entry.cleaned_at),
            cleaned_by=cleaner_name,
            # Cofnąć można tylko ostatni wpis dla pokoju - inaczej historia przestałaby się zgadzać.
            can_undo=entry.id in latest_ids,
        )
        for entry, room_name, location_name, cleaner_name in rows
    ]


@router.delete("/history/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def undo_cleaning(
    entry_id: PathId,
    current_user: User = Depends(get_current_cleaning_user),
    db: DbSession = Depends(get_db),
):
    entry = db.scalar(
        select(RoomCleaning)
        .join(Resource, RoomCleaning.room_id == Resource.id)
        .join(Location, Resource.location_id == Location.id)
        .where(RoomCleaning.id == entry_id, *_scope(current_user))
    )
    # Sprzątający może cofnąć tylko własny wpis; cudzy traktujemy jak nieistniejący.
    if not entry or (current_user.role != ADMINISTRATOR and entry.cleaned_by_id != current_user.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entry not found")

    latest_id = db.scalar(select(func.max(RoomCleaning.id)).where(RoomCleaning.room_id == entry.room_id))
    if entry.id != latest_id:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only the latest entry can be undone")

    db.delete(entry)
    db.commit()


@router.get("/schedule", response_model=list[CleaningScheduleItem])
def get_schedule(current_user: User = Depends(get_current_cleaning_user), db: DbSession = Depends(get_db)):
    owner_id = _owner_id(current_user)
    if owner_id is None:
        return []

    rows = db.execute(
        select(
            Booking.id,
            Booking.resource_id,
            Resource.name,
            Location.id,
            Location.name,
            Booking.check_in,
            Booking.check_out,
        )
        .join(Resource, Booking.resource_id == Resource.id)
        .join(Location, Resource.location_id == Location.id)
        .where(*_scope(current_user), Resource.is_active.is_(True), Resource.is_whole_location.is_(False))
        .order_by(Booking.start_at)
    ).all()
    return [
        CleaningScheduleItem(
            id=reservation_id,
            room_id=room_id,
            room_name=room_name,
            location_id=location_id,
            location_name=location_name,
            check_in=check_in,
            check_out=check_out,
        )
        for reservation_id, room_id, room_name, location_id, location_name, check_in, check_out in rows
    ]
