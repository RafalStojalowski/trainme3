"""Usługi lokalu (punkty usługowe, gabinety) - edytowane na stronie szczegółów lokalu."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from app.core.errors import ConflictError, InvalidInputError, NotFoundError
from app.core.locations import get_owned_location
from app.core.modules import visible_location_conditions
from app.models import Location, Offering, Resource, User
from app.schemas import OfferingOut, OfferingWrite

MAX_OFFERINGS_PER_LOCATION = 200


def _get_owned_offering(db: DbSession, user: User, offering_id: int) -> Offering:
    offering = db.scalar(
        select(Offering)
        .join(Location, Offering.location_id == Location.id)
        .where(Offering.id == offering_id, *visible_location_conditions(db, user))
        .options(selectinload(Offering.resources))
    )
    if not offering:
        raise NotFoundError("Offering not found")
    return offering


def _resources_of_location(db: DbSession, location_id: int, resource_ids: list[int]) -> list[Resource]:
    """Zasoby przypisane do usługi muszą należeć do tego samego lokalu - inaczej 422."""
    if not resource_ids:
        return []
    unique_ids = set(resource_ids)
    resources = list(
        db.scalars(select(Resource).where(Resource.id.in_(unique_ids), Resource.location_id == location_id))
    )
    if len(resources) != len(unique_ids):
        raise InvalidInputError("Resource does not belong to this location")
    return resources


def _offering_out(offering: Offering) -> OfferingOut:
    return OfferingOut(
        id=offering.id,
        location_id=offering.location_id,
        name=offering.name,
        description=offering.description,
        duration_minutes=offering.duration_minutes,
        price=offering.price,
        is_active=offering.is_active,
        resource_ids=[resource.id for resource in offering.resources],
    )


def list_offerings(db: DbSession, user: User, location_id: int):
    location = get_owned_location(db, user, location_id)
    offerings = db.scalars(
        select(Offering)
        .where(Offering.location_id == location.id)
        .options(selectinload(Offering.resources))
        .order_by(Offering.id)
    )
    return [_offering_out(offering) for offering in offerings]


def create_offering(db: DbSession, user: User, location_id: int, payload: OfferingWrite):
    location = get_owned_location(db, user, location_id)
    count = db.scalar(select(func.count(Offering.id)).where(Offering.location_id == location.id))
    if count >= MAX_OFFERINGS_PER_LOCATION:
        raise ConflictError("Too many offerings")
    offering = Offering(
        location_id=location.id,
        name=payload.name,
        description=payload.description,
        duration_minutes=payload.duration_minutes,
        price=payload.price,
        is_active=payload.is_active,
        resources=_resources_of_location(db, location.id, payload.resource_ids),
    )
    db.add(offering)
    db.commit()
    db.refresh(offering)
    return _offering_out(offering)


def update_offering(db: DbSession, user: User, offering_id: int, payload: OfferingWrite):
    offering = _get_owned_offering(db, user, offering_id)
    offering.name = payload.name
    offering.description = payload.description
    offering.duration_minutes = payload.duration_minutes
    offering.price = payload.price
    offering.is_active = payload.is_active
    offering.resources = _resources_of_location(db, offering.location_id, payload.resource_ids)
    db.commit()
    db.refresh(offering)
    return _offering_out(offering)


def delete_offering(db: DbSession, user: User, offering_id: int) -> None:
    # Rezerwacje zostają (offering_id -> NULL). Żeby tylko ukryć usługę przed asystentem, wystarczy is_active=False.
    db.delete(_get_owned_offering(db, user, offering_id))
    db.commit()
