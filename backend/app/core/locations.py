from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from app.core.errors import ConflictError, NotFoundError
from app.core.modules import (
    ensure_whole_location_resources,
    load_workspace,
    mode_resources,
    resource_mode_condition,
    visible_location_conditions,
    workspace_for,
)
from app.core.room_state import rooms_needing_cleaning
from app.core.specialists import (
    check_placements,
    delete_orphaned_specialist,
    new_specialist_id,
    sync_specialist_details,
)
from app.core.usage import ensure_client_usage
from app.core.venue_types import CLINIC, VENUE_TYPES_BY_KEY
from app.models import Booking, Location, Resource, RoomCleaning, User
from app.schemas import (
    BookingOut,
    LocationCreate,
    LocationDetailOut,
    ResourceActiveUpdate,
    ResourceCreate,
    ResourceOption,
    ResourceOut,
    RoomCleaningStateUpdate,
)


def get_owned_location(db: DbSession, user: User, location_id: int) -> Location:
    location = db.scalar(
        select(Location).where(Location.id == location_id, *visible_location_conditions(db, user))
    )
    if not location:
        raise NotFoundError("Location not found")
    return location


def get_owned_resource(db: DbSession, user: User, resource_id: int) -> Resource:
    resource = db.scalar(
        select(Resource).join(Location, Resource.location_id == Location.id).where(
            Resource.id == resource_id,
            *visible_location_conditions(db, user),
            # Pokoje są ukryte w trybie „cały lokal” i odwrotnie.
            resource_mode_condition(workspace_for(db, user)),
        )
    )
    if not resource:
        raise NotFoundError("Resource not found")
    return resource


def list_locations(db: DbSession, user: User):
    ensure_client_usage(db, user)

    return db.scalars(
        select(Location).where(*visible_location_conditions(db, user)).order_by(Location.id)
    ).all()


def create_location(db: DbSession, user: User, payload: LocationCreate):
    workspace = workspace_for(db, user)
    location = Location(
        user_id=user.id,
        venue_type=workspace.venue_type,
        name=payload.name,
        address=payload.address,
        description=payload.description,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    db.add(location)
    db.flush()
    if not workspace.use_rooms:
        ensure_whole_location_resources(db, user.id)
    venue_type = VENUE_TYPES_BY_KEY[workspace.venue_type]
    if venue_type.uses_services:
        # Punkt usługowy / gabinet bez stanowiska nie ma kalendarza ani wolnych terminów - zaczynamy od jednego.
        db.add(
            Resource(
                location_id=location.id,
                name=f"{venue_type.resource_label[0].capitalize()} 1",
                capacity=1,
                price=0,
                specialist_id=new_specialist_id(db, user) if workspace.venue_type == CLINIC else None,
            )
        )
    db.commit()
    db.refresh(location)
    return location


def _mark_cleaning_state(db: DbSession, resources: list[ResourceOut]) -> list[ResourceOut]:
    dirty = rooms_needing_cleaning(db, [resource.id for resource in resources])
    for resource in resources:
        resource.needs_cleaning = resource.id in dirty
    return resources


def _current_booking(resource: Resource) -> Booking | None:
    today = date.today()
    return next((b for b in resource.bookings if b.check_in <= today <= b.check_out), None)


def _resource_out(resource: Resource) -> ResourceOut:
    current = _current_booking(resource)
    return ResourceOut(
        id=resource.id,
        name=resource.name,
        capacity=resource.capacity,
        price=resource.price,
        description=resource.description,
        is_active=resource.is_active,
        current_booking=BookingOut.model_validate(current) if current else None,
        specialist_id=resource.specialist_id,
        booking_count=len(resource.bookings),
    )


def _resources_out(db: DbSession, resources: list[Resource]) -> list[ResourceOut]:
    return _mark_cleaning_state(db, [_resource_out(resource) for resource in resources])


def _get_location_with_resources(db: DbSession, user: User, location_id: int) -> Location:
    location = db.scalar(
        select(Location)
        .where(Location.id == location_id, *visible_location_conditions(db, user))
        .options(selectinload(Location.resources).selectinload(Resource.bookings))
    )
    if not location:
        raise NotFoundError("Location not found")
    return location


def _location_detail_out(db: DbSession, location: Location) -> LocationDetailOut:
    return LocationDetailOut(
        id=location.id,
        name=location.name,
        address=location.address,
        description=location.description,
        latitude=location.latitude,
        longitude=location.longitude,
        resources=_resources_out(db, mode_resources(location.resources, load_workspace(db, location.user_id))),
    )


def get_location_detail(db: DbSession, user: User, location_id: int):
    ensure_client_usage(db, user)
    return _location_detail_out(db, _get_location_with_resources(db, user, location_id))


def update_location(db: DbSession, user: User, location_id: int, payload: LocationCreate):
    location = _get_location_with_resources(db, user, location_id)

    location.name = payload.name
    location.address = payload.address
    location.description = payload.description
    location.latitude = payload.latitude
    location.longitude = payload.longitude
    db.commit()
    db.refresh(location)
    return _location_detail_out(db, location)


def create_resource(db: DbSession, user: User, location_id: int, payload: ResourceCreate):
    location = get_owned_location(db, user, location_id)
    if not workspace_for(db, user).use_rooms:
        raise ConflictError("Lokale nie mają pokoi - włącz je w konfiguratorze.")

    resource = Resource(location_id=location.id, **payload.model_dump())
    if location.venue_type == CLINIC:
        resource.specialist_id = new_specialist_id(db, user)
    db.add(resource)
    db.commit()
    db.refresh(resource)
    return _resource_out(resource)


def update_resource(db: DbSession, user: User, resource_id: int, payload: ResourceCreate):
    resource = get_owned_resource(db, user, resource_id)
    for field, value in payload.model_dump().items():
        setattr(resource, field, value)
    sync_specialist_details(db, resource)
    db.commit()
    db.refresh(resource)
    return _resources_out(db, [resource])[0]


def set_resource_active(db: DbSession, user: User, resource_id: int, payload: ResourceActiveUpdate):
    """Dezaktywacja zostawia zasób i jego rezerwacje, ale chowa go przed asystentami i sprzątającymi."""
    resource = get_owned_resource(db, user, resource_id)
    if payload.is_active and not resource.is_active and resource.specialist_id is not None:
        # Godziny mogły się zmienić, gdy osoba była tu wyłączona.
        check_placements(db, user, resource.specialist_id, include_resource_id=resource.id)
    resource.is_active = payload.is_active
    db.commit()
    db.refresh(resource)
    return _resources_out(db, [resource])[0]


def set_resource_cleaning_state(db: DbSession, user: User, resource_id: int, payload: RoomCleaningStateUpdate):
    """Właściciel ręcznie oznacza pokój jako posprzątany albo jako wymagający sprzątania."""
    resource = get_owned_resource(db, user, resource_id)
    is_dirty = resource.id in rooms_needing_cleaning(db, [resource.id])

    if payload.needs_cleaning and not is_dirty:
        resource.manual_dirty_at = datetime.now(timezone.utc).replace(tzinfo=None)
    elif not payload.needs_cleaning and is_dirty:
        # Wpis w dzienniku sprzątania - tak samo jak przy oznaczeniu przez serwis sprzątający.
        db.add(RoomCleaning(room_id=resource.id, cleaned_by_id=user.id))
        resource.manual_dirty_at = None
    db.commit()
    db.refresh(resource)
    return _resources_out(db, [resource])[0]


def delete_resource(db: DbSession, user: User, resource_id: int) -> None:
    resource = get_owned_resource(db, user, resource_id)
    if resource.is_whole_location:
        raise ConflictError("Nie można usunąć całego lokalu.")
    specialist_id = resource.specialist_id
    if specialist_id is not None and resource.bookings:
        # Usunięcie skasowałoby wizyty i karty pacjentów - specjalistę z wizytami można tylko dezaktywować.
        raise ConflictError("Specialist has bookings")
    db.delete(resource)
    db.flush()
    delete_orphaned_specialist(db, specialist_id)
    db.commit()


def list_resources(db: DbSession, user: User):
    ensure_client_usage(db, user)

    rows = db.execute(
        select(Resource.id, Resource.name, Location.id, Location.name, Resource.description, Resource.is_active)
        .join(Location, Resource.location_id == Location.id)
        .where(*visible_location_conditions(db, user), resource_mode_condition(workspace_for(db, user)))
        .order_by(Location.name, Resource.name)
    ).all()
    return [
        ResourceOption(
            id=resource_id,
            name=resource_name,
            location_id=location_id,
            location_name=location_name,
            description=description,
            is_active=is_active,
        )
        for resource_id, resource_name, location_id, location_name, description, is_active in rows
    ]
