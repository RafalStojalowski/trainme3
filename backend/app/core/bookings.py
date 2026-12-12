from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from app.core.business import load_profile
from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.core.locations import get_owned_resource
from app.core.modules import WHOLE_LOCATION_NAME, visible_location_conditions, workspace_for
from app.core.room_state import room_blocked_for_stay
from app.core.slots import MAX_DAYS_AHEAD, SlotError, free_slots_for_day, insert_slot_booking, resolve_slot_request
from app.core.usage import ensure_client_usage
from app.core.venue_types import VENUE_TYPES_BY_KEY, stay_bounds
from app.models import Assistant, Booking, Location, Offering, Resource, User
from app.schemas import BookingDetailOut, BookingWrite, FreeSlotOut, NightBookingWrite, SlotBookingWrite


def list_bookings(db: DbSession, user: User):
    ensure_client_usage(db, user)
    return booking_details(db, user)


def booking_details(db: DbSession, user: User, booking_id: int | None = None, from_calls: bool = False):
    query = (
        select(Booking, Resource.name, Resource.location_id, Location.name, Assistant.name, Offering.name)
        .join(Resource, Booking.resource_id == Resource.id)
        .join(Location, Resource.location_id == Location.id)
        .outerjoin(Assistant, Booking.assistant_id == Assistant.id)
        .outerjoin(Offering, Booking.offering_id == Offering.id)
        .where(*visible_location_conditions(db, user))
        .order_by(Booking.start_at)
    )
    if booking_id is not None:
        query = query.where(Booking.id == booking_id)
    if from_calls:
        query = query.where(Booking.call_id.is_not(None))

    # Tryb „cały lokal”: rezerwacje pokoi sprzed przełączenia pokazujemy jako rezerwacje lokalu - nadal blokują
    # ten termin, a zapis zmian przenosi je na zasób „cały lokal”.
    whole_by_location: dict[int, int] = {}
    if not workspace_for(db, user).use_rooms:
        whole_by_location = dict(
            db.execute(
                select(Resource.location_id, Resource.id)
                .join(Location, Resource.location_id == Location.id)
                .where(*visible_location_conditions(db, user), Resource.is_whole_location.is_(True))
            ).all()
        )

    return [
        BookingDetailOut(
            id=booking.id,
            guest_name=booking.guest_name,
            guest_phone=booking.guest_phone,
            status=booking.status,
            call_id=booking.call_id,
            start_at=booking.start_at,
            end_at=booking.end_at,
            check_in=booking.check_in,
            check_out=booking.check_out,
            party_size=booking.party_size,
            offering_id=booking.offering_id,
            offering_name=offering_name,
            resource_id=whole_by_location.get(location_id, booking.resource_id),
            resource_name=WHOLE_LOCATION_NAME if location_id in whole_by_location else resource_name,
            location_id=location_id,
            location_name=location_name,
            assistant_id=booking.assistant_id,
            assistant_name=assistant_name,
        )
        for booking, resource_name, location_id, location_name, assistant_name, offering_name in db.execute(
            query
        ).all()
    ]


def _validate_booking(
    db: DbSession,
    user: User,
    payload: NightBookingWrite,
    exclude_id: int | None = None,
    check_cleaning: bool = True,
) -> str:
    """Zwraca oczyszczone imię gościa; rzuca 404/409/422, gdy dane są niepoprawne."""
    get_owned_resource(db, user, payload.resource_id)

    guest_name = payload.guest_name.strip()
    if not guest_name:
        raise InvalidInputError("Guest name is required")
    if payload.check_out <= payload.check_in:
        raise InvalidInputError("Check-out must be after check-in")

    overlap = Booking.overlapping(payload.resource_id, *stay_bounds(payload.check_in, payload.check_out))
    if exclude_id is not None:
        overlap = overlap.where(Booking.id != exclude_id)
    if db.scalar(overlap.limit(1)) is not None:
        raise ConflictError("Resource is already booked in this period")
    if check_cleaning and room_blocked_for_stay(db, payload.resource_id, payload.check_in, payload.check_out):
        raise ConflictError("Room needs cleaning")
    return guest_name


def create_booking(db: DbSession, user: User, payload: BookingWrite):
    # Rezerwacja ręczna: bez asystenta, od razu potwierdzona.
    booking_id = save_new_booking(db, user, payload, assistant_id=None, call_id=None)
    return booking_details(db, user, booking_id)[0]


def _guest_fields(payload) -> tuple[str, str | None]:
    guest_name = payload.guest_name.strip()
    if not guest_name:
        raise InvalidInputError("Guest name is required")
    return guest_name, (payload.guest_phone or "").strip() or None


def _check_kind(db: DbSession, user: User, payload) -> None:
    """Rodzaj rezerwacji musi pasować do typu lokali konta (noclegi - noce, pozostałe - godziny)."""
    unit = VENUE_TYPES_BY_KEY[workspace_for(db, user).venue_type].unit
    if payload.kind != unit:
        raise InvalidInputError("Booking kind does not match venue type")


def _slot_request(db: DbSession, user: User, payload: SlotBookingWrite, check_elsewhere: bool = True):
    workspace = workspace_for(db, user)
    venue_type = VENUE_TYPES_BY_KEY[workspace.venue_type]
    try:
        return resolve_slot_request(
            db,
            workspace.owner_id,
            workspace.venue_type,
            payload.resource_id,
            payload.start_at,
            payload.party_size,
            payload.offering_id,
            uses_party_size=venue_type.uses_party_size,
            uses_services=venue_type.uses_services,
            enforce_hours=False,
            check_elsewhere=check_elsewhere,
        )
    except SlotError as error:
        raise ConflictError(str(error)) from None


def save_new_booking(db: DbSession, user: User, payload, assistant_id: int | None, call_id: int | None) -> int:
    """Rezerwacja wprowadzona przez właściciela (ręcznie albo na podstawie rozmowy) - od razu potwierdzona."""
    _check_kind(db, user, payload)
    guest_name, guest_phone = _guest_fields(payload)
    if payload.kind == "slot":
        request = _slot_request(db, user, payload)
        booking_id = insert_slot_booking(
            db, request, guest_name, guest_phone, status="confirmed", assistant_id=assistant_id, call_id=call_id
        )
        if booking_id is None:
            raise ConflictError("Ten termin jest już zajęty.")
        return booking_id

    _validate_booking(db, user, payload)
    start_at, end_at = stay_bounds(payload.check_in, payload.check_out)
    booking = Booking(
        resource_id=payload.resource_id,
        guest_name=guest_name,
        guest_phone=guest_phone,
        start_at=start_at,
        end_at=end_at,
        assistant_id=assistant_id,
        status="confirmed",
        call_id=call_id,
    )
    db.add(booking)
    db.commit()
    return booking.id


def _get_owned_booking(db: DbSession, user: User, booking_id: int) -> Booking:
    booking = db.scalar(
        select(Booking)
        .join(Resource, Booking.resource_id == Resource.id)
        .join(Location, Resource.location_id == Location.id)
        .where(Booking.id == booking_id, *visible_location_conditions(db, user))
    )
    if not booking:
        raise NotFoundError("Booking not found")
    return booking


def confirm_booking(db: DbSession, user: User, booking_id: int, payload: BookingWrite):
    """Zapisuje ewentualne poprawki właściciela i potwierdza rezerwację przyjętą przez asystenta."""
    result = update_booking(db, user, booking_id, payload)
    booking = _get_owned_booking(db, user, booking_id)
    booking.status = "confirmed"
    db.commit()
    result.status = "confirmed"
    return result


def reject_booking(db: DbSession, user: User, booking_id: int) -> None:
    """Odrzuca rezerwację czekającą na potwierdzenie - termin wraca do puli wolnych."""
    booking = _get_owned_booking(db, user, booking_id)
    if booking.status != "pending":
        raise ConflictError("Only pending bookings can be rejected")
    db.delete(booking)
    db.commit()


def update_booking(db: DbSession, user: User, booking_id: int, payload: BookingWrite):
    booking = _get_owned_booking(db, user, booking_id)
    _check_kind(db, user, payload)

    if payload.kind == "slot":
        guest_name, guest_phone = _guest_fields(payload)
        # Potwierdzenie albo poprawka danych gościa nie zmienia terminu - wtedy nie blokujemy zapisu godzinami pracy.
        moved = (booking.resource_id, booking.start_at, booking.offering_id) != (
            payload.resource_id,
            payload.start_at.replace(second=0, microsecond=0, tzinfo=None),
            payload.offering_id,
        )
        request = _slot_request(db, user, payload, check_elsewhere=moved)
        overlap = Booking.overlapping(request.resource.id, request.start_at, request.end_at).where(
            Booking.id != booking.id
        )
        if db.scalar(overlap.limit(1)) is not None:
            raise ConflictError("Ten termin jest już zajęty.")
        booking.resource_id = request.resource.id
        booking.start_at, booking.end_at = request.start_at, request.end_at
        booking.party_size = request.party_size
        booking.offering_id = request.offering.id if request.offering else None
        booking.guest_name, booking.guest_phone = guest_name, guest_phone
        db.commit()
        return booking_details(db, user, booking.id)[0]

    # Sam pobyt gościa, który już mieszka w pokoju, edytować można zawsze - sprawdzamy tylko zmianę zasobu lub dat.
    moved = (booking.resource_id, booking.check_in, booking.check_out) != (
        payload.resource_id,
        payload.check_in,
        payload.check_out,
    )
    guest_name = _validate_booking(db, user, payload, exclude_id=booking.id, check_cleaning=moved)
    booking.resource_id = payload.resource_id
    booking.guest_name = guest_name
    booking.guest_phone = (payload.guest_phone or "").strip() or None
    booking.start_at, booking.end_at = stay_bounds(payload.check_in, payload.check_out)
    db.commit()
    return booking_details(db, user, booking.id)[0]


def list_free_slots(
    db: DbSession,
    user: User,
    location_id: int,
    day: date,
    party_size: int | None,
    offering_id: int | None,
    resource_id: int | None,
):
    """Wolne godziny w lokalu w danym dniu (rezerwacje na godziny) - podpowiedź w formularzu rezerwacji."""
    if day > date.today() + timedelta(days=MAX_DAYS_AHEAD):
        return []
    location = db.scalar(
        select(Location)
        .where(Location.id == location_id, *visible_location_conditions(db, user))
        .options(selectinload(Location.resources), selectinload(Location.offerings).selectinload(Offering.resources))
    )
    if not location:
        raise NotFoundError("Location not found")
    offering = next((o for o in location.offerings if o.id == offering_id), None) if offering_id else None
    if offering_id and offering is None:
        raise NotFoundError("Offering not found")
    slots = free_slots_for_day(db, load_profile(db, user.id), location, day, party_size, offering, resource_id)
    return [
        FreeSlotOut(
            resource_id=resource.id,
            resource_name=resource.name,
            location_id=location.id,
            location_name=location.name,
            start_at=start,
            end_at=end,
        )
        for start, end, resource in slots
    ]
