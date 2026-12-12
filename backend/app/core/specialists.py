"""Specjaliści gabinetów: jedna osoba może przyjmować w kilku lokalizacjach.

Przypisanie osoby do lokalizacji to osobny zasób (resources), więc kalendarz, usługi i rezerwacje działają jak dla
każdego innego zasobu. Zasoby tej samej osoby łączy specialist_id. Pilnujemy dwóch rzeczy:
- godziny pracy osoby w różnych lokalizacjach nie mogą się nakładać (tutaj),
- wizyty osoby nie mogą się nakładać, niezależnie od lokalizacji (Booking.overlapping).
"""

import datetime

from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session as DbSession

from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.core.modules import visible_location_conditions, workspace_for
from app.core.venue_types import CLINIC
from app.models import Booking, Location, Resource, Specialist, User
from app.schemas import WEEKDAY_KEYS, OpeningHours, SpecialistOut, SpecialistPlacementOut, SpecialistWrite

MAX_SPECIALISTS = 500

WEEKDAY_LABELS = {
    "mon": "poniedziałek",
    "tue": "wtorek",
    "wed": "środa",
    "thu": "czwartek",
    "fri": "piątek",
    "sat": "sobota",
    "sun": "niedziela",
}


def load_working_hours(resource: Resource) -> OpeningHours | None:
    """None = godziny jak w lokalizacji."""
    if not resource.working_hours:
        return None
    try:
        return OpeningHours.model_validate_json(resource.working_hours)
    except ValidationError:
        # Nieczytelny zapis: lepiej nie proponować żadnych terminów niż umówić wizytę poza godzinami pracy.
        return OpeningHours()


def ensure_clinic(db: DbSession, user: User) -> None:
    if workspace_for(db, user).venue_type != CLINIC:
        raise ConflictError("Lekarze są dostępni tylko dla gabinetów.")


def _placements(db: DbSession, user: User, specialist_id: int | None = None) -> list[tuple[Resource, Location]]:
    query = (
        select(Resource, Location)
        .join(Location, Resource.location_id == Location.id)
        .where(*visible_location_conditions(db, user), Resource.specialist_id.is_not(None))
        .order_by(Location.name, Location.id)
    )
    if specialist_id is not None:
        query = query.where(Resource.specialist_id == specialist_id)
    return [(resource, location) for resource, location in db.execute(query).all()]


def _specialist_out(specialist_id: int, placements: list[tuple[Resource, Location]]) -> SpecialistOut:
    first = placements[0][0]
    return SpecialistOut(
        id=specialist_id,
        name=first.name,
        description=first.description,
        placements=[
            SpecialistPlacementOut(
                resource_id=resource.id,
                location_id=location.id,
                location_name=location.name,
                is_active=resource.is_active,
                working_hours=load_working_hours(resource),
            )
            for resource, location in placements
        ],
    )


def list_specialists(db: DbSession, user: User) -> list[SpecialistOut]:
    ensure_clinic(db, user)
    grouped: dict[int, list[tuple[Resource, Location]]] = {}
    for resource, location in _placements(db, user):
        grouped.setdefault(resource.specialist_id, []).append((resource, location))
    return sorted(
        (_specialist_out(specialist_id, placements) for specialist_id, placements in grouped.items()),
        key=lambda specialist: (specialist.name.lower(), specialist.id),
    )


def get_owned_specialist(db: DbSession, user: User, specialist_id: int) -> tuple[Specialist, list]:
    specialist = db.scalar(select(Specialist).where(Specialist.id == specialist_id, Specialist.user_id == user.id))
    placements = _placements(db, user, specialist_id) if specialist else []
    if not placements:
        raise NotFoundError("Specialist not found")
    return specialist, placements


def _check_hours(hours_by_location: list[tuple[Location, OpeningHours | None]]) -> None:
    """Osoba przyjmująca w kilku lokalizacjach ma w każdej podane godziny, a te godziny się nie nakładają."""
    if len(hours_by_location) < 2:
        return
    for location, hours in hours_by_location:
        # Godziny „jak w lokalizacji” mogłyby się zmienić i po cichu nałożyć na inną lokalizację.
        if hours is None or not any(getattr(hours, key) for key in WEEKDAY_KEYS):
            raise ConflictError(f"Podaj godziny pracy w lokalizacji „{location.name}”.")
    for key in WEEKDAY_KEYS:
        ranges = sorted(
            ((item.open, item.close, location) for location, hours in hours_by_location for item in getattr(hours, key)),
            key=lambda item: (item[0], item[1]),
        )
        for previous, current in zip(ranges, ranges[1:]):
            if previous[1] > current[0]:
                raise ConflictError(
                    f"Godziny pracy nakładają się ({WEEKDAY_LABELS[key]}): "
                    f"„{previous[2].name}” i „{current[2].name}”."
                )


def _check_upcoming_visits(db: DbSession, placements: list[tuple[Resource, Location, OpeningHours | None]]) -> None:
    """Umówiona już wizyta nie może wypaść w godzinach pracy osoby w innej lokalizacji."""
    if len(placements) < 2:
        return
    for resource, location, _ in placements:
        if resource.id is None:
            continue
        visits = db.execute(
            select(Booking.start_at, Booking.end_at).where(
                Booking.resource_id == resource.id, Booking.end_at > datetime.datetime.now()
            )
        ).all()
        for start_at, end_at in visits:
            for _, other, hours in placements:
                if other.id == location.id or hours is None:
                    continue
                if any(
                    datetime.datetime.combine(start_at.date(), item.open) < end_at
                    and datetime.datetime.combine(start_at.date(), item.close) > start_at
                    for item in getattr(hours, WEEKDAY_KEYS[start_at.weekday()])
                ):
                    raise ConflictError(
                        f"Wizyta {start_at:%d.%m.%Y} o {start_at:%H:%M} w lokalizacji „{location.name}” wypada "
                        f"w godzinach pracy w lokalizacji „{other.name}”. Najpierw przełóż wizytę albo zmień godziny."
                    )


def check_placements(db: DbSession, user: User, specialist_id: int, include_resource_id: int | None = None) -> None:
    """Sprawdza zapisane godziny osoby, np. przed ponownym włączeniem jej w lokalizacji (include_resource_id)."""
    active = [
        (resource, location, load_working_hours(resource))
        for resource, location in _placements(db, user, specialist_id)
        if resource.is_active or resource.id == include_resource_id
    ]
    _check_hours([(location, hours) for _, location, hours in active])
    _check_upcoming_visits(db, active)


def _save(db: DbSession, user: User, specialist: Specialist | None, current: list, payload: SpecialistWrite):
    name = payload.name.strip()
    if not name:
        raise InvalidInputError("Podaj imię i nazwisko lekarza.")
    wanted = {placement.location_id: placement.working_hours for placement in payload.placements}
    if len(wanted) != len(payload.placements):
        raise InvalidInputError("Każda lokalizacja może wystąpić tylko raz.")

    locations = {
        location.id: location
        for location in db.scalars(
            select(Location).where(Location.id.in_(wanted), *visible_location_conditions(db, user))
        )
    }
    if len(locations) != len(wanted):
        raise NotFoundError("Location not found")

    existing = {location.id: resource for resource, location in current}
    active = [
        (location, wanted[location.id])
        for location in locations.values()
        if location.id not in existing or existing[location.id].is_active
    ]
    _check_hours(active)

    for resource, location in current:
        if location.id in wanted:
            continue
        # Usunięcie zasobu skasowałoby jego wizyty razem z kartami pacjentów.
        if db.scalar(select(Booking.id).where(Booking.resource_id == resource.id).limit(1)) is not None:
            raise ConflictError(
                f"W lokalizacji „{location.name}” są zapisane wizyty tej osoby. "
                "Zamiast usuwać przypisanie, wyłącz tę osobę na stronie lokalizacji."
            )
    _check_upcoming_visits(
        db,
        [(existing.get(location.id) or Resource(), location, hours) for location, hours in active],
    )

    if specialist is None:
        specialist = Specialist(user_id=user.id)
        db.add(specialist)
        db.flush()
    for resource, location in current:
        if location.id not in wanted:
            db.delete(resource)
    for location_id, hours in wanted.items():
        resource = existing.get(location_id)
        if resource is None:
            resource = Resource(location_id=location_id, specialist_id=specialist.id, capacity=1, price=0)
            db.add(resource)
        resource.name = name
        resource.description = payload.description.strip()
        resource.working_hours = hours.model_dump_json() if hours else None
    db.commit()
    return _specialist_out(specialist.id, _placements(db, user, specialist.id))


def create_specialist(db: DbSession, user: User, payload: SpecialistWrite) -> SpecialistOut:
    ensure_clinic(db, user)
    if db.scalar(select(func.count(Specialist.id)).where(Specialist.user_id == user.id)) >= MAX_SPECIALISTS:
        raise ConflictError("Osiągnięto limit lekarzy.")
    return _save(db, user, None, [], payload)


def update_specialist(db: DbSession, user: User, specialist_id: int, payload: SpecialistWrite) -> SpecialistOut:
    ensure_clinic(db, user)
    specialist, current = get_owned_specialist(db, user, specialist_id)
    return _save(db, user, specialist, current, payload)


def new_specialist_id(db: DbSession, user: User) -> int:
    """Osoba dla zasobu zakładanego na stronie lokalizacji (bez commit)."""
    specialist = Specialist(user_id=user.id)
    db.add(specialist)
    db.flush()
    return specialist.id


def sync_specialist_details(db: DbSession, resource: Resource) -> None:
    """Nazwa i opis są wspólne dla wszystkich lokalizacji osoby (bez commit)."""
    if resource.specialist_id is None:
        return
    for other in db.scalars(select(Resource).where(Resource.specialist_id == resource.specialist_id)):
        other.name, other.description = resource.name, resource.description


def unlink_account(db: DbSession, account_id: int) -> None:
    """Odłącza konto od lekarza, bo przestaje istnieć albo nie należy już do tego gabinetu (bez commit)."""
    db.execute(update(Specialist).where(Specialist.account_id == account_id).values(account_id=None))


def delete_orphaned_specialist(db: DbSession, specialist_id: int | None) -> None:
    """Usuwa osobę, która nie jest już przypisana do żadnej lokalizacji (bez commit)."""
    if specialist_id is None:
        return
    if db.scalar(select(Resource.id).where(Resource.specialist_id == specialist_id).limit(1)) is None:
        db.execute(delete(Specialist).where(Specialist.id == specialist_id))
