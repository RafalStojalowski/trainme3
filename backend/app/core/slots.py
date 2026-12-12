"""Rezerwacje na godziny (restauracje, punkty usługowe, gabinety): wolne terminy i sprawdzanie rezerwacji.

Termin to przedział [start, start + długość). Długość wynika z usługi (punkty usługowe, gabinety) albo z długości
rezerwacji ustawionej w głównych informacjach / szczegółach lokalu (restauracje). Starty co SLOT_STEP_MINUTES
w godzinach otwarcia - rezerwacja musi się zmieścić w jednym przedziale otwarcia.
"""

import datetime
from dataclasses import dataclass

from sqlalchemy import DateTime, Integer, String, insert, literal, or_, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import aliased, selectinload

from app.core.business import (
    booking_minutes_for,
    closed_dates_for,
    load_location_details,
    load_profile,
    opening_hours_for,
)
from app.core.modules import location_conditions
from app.core.specialists import load_working_hours
from app.core.venue_types import SLOT_STEP_MINUTES
from app.models import Booking, Location, Offering, Resource
from app.schemas import WEEKDAY_KEYS, BusinessProfile

# Jak daleko w przód asystent szuka terminów i ile propozycji zwraca.
MAX_DAYS_AHEAD = 365
MAX_PROPOSALS = 6


class SlotError(Exception):
    """Komunikat po polsku - bezpieczny do pokazania właścicielowi i do przekazania rozmówcy przez asystenta."""


@dataclass
class SlotRequest:
    resource: Resource
    location: Location
    offering: Offering | None
    start_at: datetime.datetime
    end_at: datetime.datetime
    party_size: int | None


def _now() -> datetime.datetime:
    return datetime.datetime.now().replace(second=0, microsecond=0)


def opening_ranges(
    profile: BusinessProfile, location: Location, day: datetime.date
) -> list[tuple[datetime.datetime, datetime.datetime]]:
    details = load_location_details(location)
    if day in closed_dates_for(profile, details):
        return []
    hours = opening_hours_for(profile, details)
    return [
        (datetime.datetime.combine(day, r.open), datetime.datetime.combine(day, r.close))
        for r in getattr(hours, WEEKDAY_KEYS[day.weekday()])
    ]


def resource_ranges(
    location_ranges: list[tuple[datetime.datetime, datetime.datetime]], resource: Resource, day: datetime.date
) -> list[tuple[datetime.datetime, datetime.datetime]]:
    """Kiedy zasób przyjmuje rezerwacje: godziny lokalu, a dla specjalisty z własnymi godzinami - część wspólna."""
    hours = load_working_hours(resource)
    if hours is None:
        return location_ranges
    common = []
    for item in getattr(hours, WEEKDAY_KEYS[day.weekday()]):
        start, end = datetime.datetime.combine(day, item.open), datetime.datetime.combine(day, item.close)
        for range_start, range_end in location_ranges:
            if max(start, range_start) < min(end, range_end):
                common.append((max(start, range_start), min(end, range_end)))
    return common


def working_elsewhere(
    db: DbSession, profile: BusinessProfile, resource: Resource, start_at: datetime.datetime, end_at: datetime.datetime
) -> Location | None:
    """Lokalizacja, w której specjalista ma wtedy godziny pracy (inna niż ta, której dotyczy rezerwacja)."""
    if resource.specialist_id is None:
        return None
    rows = db.execute(
        select(Resource, Location)
        .join(Location, Resource.location_id == Location.id)
        .where(
            Resource.specialist_id == resource.specialist_id,
            Resource.id != resource.id,
            Resource.is_active.is_(True),
        )
    ).all()
    day = start_at.date()
    for other, location in rows:
        hours = load_working_hours(other)
        if hours is None or day in closed_dates_for(profile, load_location_details(location)):
            continue
        for item in getattr(hours, WEEKDAY_KEYS[day.weekday()]):
            if datetime.datetime.combine(day, item.open) < end_at and datetime.datetime.combine(day, item.close) > start_at:
                return location
    return None


def duration_minutes(profile: BusinessProfile, location: Location, offering: Offering | None) -> int:
    if offering is not None:
        return offering.duration_minutes
    return booking_minutes_for(profile, load_location_details(location))


def eligible_resources(location: Location, party_size: int | None, offering: Offering | None) -> list[Resource]:
    """Aktywne zasoby lokalu, które mogą obsłużyć rezerwację - od najmniejszego pasującego (stoliki)."""
    resources = [r for r in location.resources if r.is_active]
    if offering is not None and offering.resources:
        allowed = {r.id for r in offering.resources}
        resources = [r for r in resources if r.id in allowed]
    if party_size:
        resources = [r for r in resources if r.capacity >= party_size]
    return sorted(resources, key=lambda r: (r.capacity, r.id))


def _busy(db: DbSession, resource_ids: list[int], start: datetime.datetime, end: datetime.datetime):
    busy: dict[int, list[tuple[datetime.datetime, datetime.datetime]]] = {}
    if not resource_ids:
        return busy
    booked = aliased(Resource)
    rows = db.execute(
        select(Resource.id, Booking.start_at, Booking.end_at)
        .select_from(Booking)
        .join(booked, Booking.resource_id == booked.id)
        # Specjalistę zajmują też jego wizyty w innych lokalizacjach.
        .join(Resource, or_(Resource.id == booked.id, Resource.specialist_id == booked.specialist_id))
        .where(Resource.id.in_(resource_ids), Booking.start_at < end, Booking.end_at > start)
    ).all()
    for resource_id, booking_start, booking_end in rows:
        busy.setdefault(resource_id, []).append((booking_start, booking_end))
    return busy


def _is_free(busy: list[tuple[datetime.datetime, datetime.datetime]], start, end) -> bool:
    return all(not (b_start < end and b_end > start) for b_start, b_end in busy)


def free_slots_for_day(
    db: DbSession,
    profile: BusinessProfile,
    location: Location,
    day: datetime.date,
    party_size: int | None,
    offering: Offering | None,
    resource_id: int | None = None,
) -> list[tuple[datetime.datetime, datetime.datetime, Resource]]:
    """Wolne terminy w danym dniu: (start, koniec, zasób). Dla każdego startu najmniejszy pasujący zasób."""
    resources = eligible_resources(location, party_size, offering)
    if resource_id is not None:
        resources = [r for r in resources if r.id == resource_id]
    ranges = opening_ranges(profile, location, day)
    if not resources or not ranges:
        return []

    length = datetime.timedelta(minutes=duration_minutes(profile, location, offering))
    step = datetime.timedelta(minutes=SLOT_STEP_MINUTES)
    busy = _busy(db, [r.id for r in resources], ranges[0][0], ranges[-1][1])
    now = _now()
    available = {r.id: resource_ranges(ranges, r, day) for r in resources}

    slots = []
    for range_start, range_end in ranges:
        start = range_start
        while start + length <= range_end:
            if start >= now:
                resource = next(
                    (
                        r
                        for r in resources
                        if any(a <= start and start + length <= b for a, b in available[r.id])
                        and _is_free(busy.get(r.id, []), start, start + length)
                    ),
                    None,
                )
                if resource is not None:
                    slots.append((start, start + length, resource))
            start += step
    return slots


def nearest_slots(
    slots: list[tuple[datetime.datetime, datetime.datetime, Resource]],
    preferred: datetime.datetime | None,
    limit: int = MAX_PROPOSALS,
):
    if preferred is None:
        return slots[:limit]
    return sorted(slots, key=lambda slot: abs((slot[0] - preferred).total_seconds()))[:limit]


def visible_locations(db: DbSession, owner_id: int, venue_type: str) -> list[Location]:
    return list(
        db.scalars(
            select(Location)
            .where(*location_conditions(owner_id, venue_type))
            .options(
                selectinload(Location.resources),
                selectinload(Location.offerings).selectinload(Offering.resources),
            )
            .order_by(Location.id)
        )
    )


def resolve_slot_request(
    db: DbSession,
    owner_id: int,
    venue_type: str,
    resource_id: int,
    start_at: datetime.datetime,
    party_size: int | None,
    offering_id: int | None,
    uses_party_size: bool,
    uses_services: bool,
    enforce_hours: bool,
    check_elsewhere: bool = True,
) -> SlotRequest:
    """Sprawdza rezerwację na godzinę. enforce_hours=True (asystent): termin w przyszłości i w godzinach
    otwarcia. Właściciel może wpisać rezerwację o dowolnej porze - zna swój lokal najlepiej. Wyjątek
    (check_elsewhere): specjalisty nie da się umówić, gdy pracuje wtedy w innej lokalizacji."""
    row = db.execute(
        select(Resource, Location)
        .join(Location, Resource.location_id == Location.id)
        .where(Resource.id == resource_id, *location_conditions(owner_id, venue_type))
    ).first()
    if not row:
        raise SlotError("Nie znaleziono takiego zasobu w Twoich lokalach.")
    resource, location = row
    if enforce_hours and not resource.is_active:
        raise SlotError("Ten termin jest niedostępny.")

    start_at = start_at.replace(second=0, microsecond=0, tzinfo=None)
    offering = None
    if uses_services:
        if offering_id is None:
            raise SlotError("Wybierz usługę.")
        offering = db.scalar(
            select(Offering)
            .where(Offering.id == offering_id, Offering.location_id == location.id)
            .options(selectinload(Offering.resources))
        )
        if offering is None or (enforce_hours and not offering.is_active):
            raise SlotError("Ta usługa nie jest dostępna w wybranym lokalu.")
        if offering.resources and resource.id not in {r.id for r in offering.resources}:
            raise SlotError(f"Usługi „{offering.name}” nie wykonuje {resource.name}.")
    if uses_party_size:
        if not party_size:
            raise SlotError("Podaj liczbę osób.")
        if party_size > resource.capacity:
            raise SlotError(f"{resource.name} mieści najwyżej {resource.capacity} os.")
    else:
        party_size = None

    profile = load_profile(db, owner_id)
    end_at = start_at + datetime.timedelta(minutes=duration_minutes(profile, location, offering))

    if enforce_hours:
        if start_at < _now():
            raise SlotError("Ten termin już minął.")
        if start_at.date() > datetime.date.today() + datetime.timedelta(days=MAX_DAYS_AHEAD):
            raise SlotError("Rezerwacje przyjmujemy najwyżej na rok do przodu.")
        ranges = opening_ranges(profile, location, start_at.date())
        if not any(range_start <= start_at and end_at <= range_end for range_start, range_end in ranges):
            raise SlotError("Lokal jest wtedy zamknięty albo rezerwacja nie zmieści się przed zamknięciem.")
        available = resource_ranges(ranges, resource, start_at.date())
        if not any(range_start <= start_at and end_at <= range_end for range_start, range_end in available):
            raise SlotError(f"{resource.name} nie przyjmuje wtedy w tej lokalizacji.")

    if check_elsewhere:
        elsewhere = working_elsewhere(db, profile, resource, start_at, end_at)
        if elsewhere is not None:
            raise SlotError(f"{resource.name} pracuje wtedy w lokalizacji „{elsewhere.name}”.")

    return SlotRequest(resource, location, offering, start_at, end_at, party_size)


def insert_slot_booking(
    db: DbSession,
    request: SlotRequest,
    guest_name: str,
    guest_phone: str | None,
    status: str,
    assistant_id: int | None,
    call_id: int | None,
) -> int | None:
    """Sprawdzenie wolnego terminu i zapis w jednym poleceniu SQL - równoległe rozmowy nie zajmą tego samego
    zasobu. Zwraca id rezerwacji albo None, gdy termin jest już zajęty."""
    result = db.execute(
        insert(Booking)
        .from_select(
            [
                "resource_id",
                "guest_name",
                "guest_phone",
                "start_at",
                "end_at",
                "party_size",
                "offering_id",
                "assistant_id",
                "status",
                "call_id",
            ],
            select(
                literal(request.resource.id, Integer),
                literal(guest_name, String),
                literal(guest_phone, String),
                literal(request.start_at, DateTime),
                literal(request.end_at, DateTime),
                literal(request.party_size, Integer),
                literal(request.offering.id if request.offering else None, Integer),
                literal(assistant_id, Integer),
                literal(status, String),
                literal(call_id, Integer),
            ).where(~Booking.overlapping(request.resource.id, request.start_at, request.end_at).exists()),
        )
        .returning(Booking.id)
    )
    booking_id = result.scalar()
    if booking_id is None:
        db.rollback()
        return None
    db.commit()
    return booking_id
