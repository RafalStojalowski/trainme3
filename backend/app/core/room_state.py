import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.core.modules import CLEANING, load_workspace
from app.models import Booking, Location, Resource, RoomCleaning


def needs_cleaning(
    last_checkout: datetime.date | None,
    last_cleaned_at: datetime.datetime | None,
    manual_dirty_at: datetime.datetime | None = None,
) -> bool:
    """Pokój wymaga sprzątania, gdy po ostatnim sprzątaniu ktoś się z niego wymeldował
    albo właściciel ręcznie oznaczył go jako brudny."""
    if manual_dirty_at is not None and (last_cleaned_at is None or last_cleaned_at < manual_dirty_at):
        return True
    cleaned_date = cleaned_on(last_cleaned_at)
    return last_checkout is not None and (cleaned_date is None or cleaned_date < last_checkout)


def cleaned_on(cleaned_at: datetime.datetime | None) -> datetime.date | None:
    # W bazie czasy są zapisane jako UTC bez strefy; porównujemy po dacie lokalnej.
    if cleaned_at is None:
        return None
    return cleaned_at.replace(tzinfo=datetime.timezone.utc).astimezone().date()


def rooms_needing_cleaning(db: DbSession, room_ids: list[int]) -> set[int]:
    if not room_ids:
        return set()

    # Bez modułu sprzątania nikt nie oznacza pokoi jako posprzątanych - nie mogą więc blokować pobytów.
    room_owners = db.execute(
        select(Resource.id, Location.user_id)
        .join(Location, Resource.location_id == Location.id)
        .where(Resource.id.in_(room_ids), Resource.is_whole_location.is_(False))
    ).all()
    owners_with_cleaning = {
        owner_id for owner_id in {owner for _, owner in room_owners} if load_workspace(db, owner_id).has(CLEANING)
    }
    room_ids = [room_id for room_id, owner_id in room_owners if owner_id in owners_with_cleaning]
    if not room_ids:
        return set()

    today = datetime.date.today()
    last_checkouts = dict(
        db.execute(
            select(Booking.resource_id, func.max(Booking.check_out))
            .where(Booking.resource_id.in_(room_ids), Booking.check_out <= today)
            .group_by(Booking.resource_id)
        ).all()
    )
    last_cleanings = dict(
        db.execute(
            select(RoomCleaning.room_id, func.max(RoomCleaning.cleaned_at))
            .where(RoomCleaning.room_id.in_(room_ids))
            .group_by(RoomCleaning.room_id)
        ).all()
    )
    manual = dict(db.execute(select(Resource.id, Resource.manual_dirty_at).where(Resource.id.in_(room_ids))).all())
    return {
        room_id
        for room_id in room_ids
        if needs_cleaning(last_checkouts.get(room_id), last_cleanings.get(room_id), manual.get(room_id))
    }


def blocks_stay(check_in: datetime.date, check_out: datetime.date) -> bool:
    """Pobyt wymagający gotowego pokoju już teraz, czyli obejmujący dzisiejszy dzień.

    Rezerwacje na przyszłe daty są dozwolone - do przyjazdu pokój zdąży zostać posprzątany,
    a dopisywanie pobytów z przeszłości (zaległe wpisy) niczego fizycznie nie zajmuje.
    """
    today = datetime.date.today()
    return check_in <= today < check_out


def room_blocked_for_stay(db: DbSession, room_id: int, check_in: datetime.date, check_out: datetime.date) -> bool:
    return blocks_stay(check_in, check_out) and room_id in rooms_needing_cleaning(db, [room_id])
