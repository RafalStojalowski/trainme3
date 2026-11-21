"""Usługi lokalu (punkty usługowe, gabinety) - edytowane na stronie szczegółów lokalu."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_manager
from app.database import get_db
from app.models import Location, Offering, Resource, User
from app.modules import VENUES, require_module, visible_location_conditions
from app.schemas import OfferingOut, OfferingWrite, PathId

router = APIRouter(prefix="/api", tags=["offerings"], dependencies=[Depends(require_module(VENUES))])

MAX_OFFERINGS_PER_LOCATION = 200


def _get_owned_location(db: DbSession, user: User, location_id: int) -> Location:
    location = db.scalar(
        select(Location)
        .where(Location.id == location_id, *visible_location_conditions(db, user))
        .options(selectinload(Location.resources))
    )
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")
    return location


def _get_owned_offering(db: DbSession, user: User, offering_id: int) -> Offering:
    offering = db.scalar(
        select(Offering)
        .join(Location, Offering.location_id == Location.id)
        .where(Offering.id == offering_id, *visible_location_conditions(db, user))
        .options(selectinload(Offering.resources))
    )
    if not offering:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Offering not found")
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
        raise HTTPException(status_code=422, detail="Resource does not belong to this location")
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


@router.get("/locations/{location_id}/offerings", response_model=list[OfferingOut])
def list_offerings(
    location_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    location = _get_owned_location(db, current_user, location_id)
    offerings = db.scalars(
        select(Offering)
        .where(Offering.location_id == location.id)
        .options(selectinload(Offering.resources))
        .order_by(Offering.id)
    )
    return [_offering_out(offering) for offering in offerings]


@router.post("/locations/{location_id}/offerings", response_model=OfferingOut, status_code=status.HTTP_201_CREATED)
def create_offering(
    location_id: PathId,
    payload: OfferingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    location = _get_owned_location(db, current_user, location_id)
    count = db.scalar(select(func.count(Offering.id)).where(Offering.location_id == location.id))
    if count >= MAX_OFFERINGS_PER_LOCATION:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Too many offerings")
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


@router.put("/offerings/{offering_id}", response_model=OfferingOut)
def update_offering(
    offering_id: PathId,
    payload: OfferingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    offering = _get_owned_offering(db, current_user, offering_id)
    offering.name = payload.name
    offering.description = payload.description
    offering.duration_minutes = payload.duration_minutes
    offering.price = payload.price
    offering.is_active = payload.is_active
    offering.resources = _resources_of_location(db, offering.location_id, payload.resource_ids)
    db.commit()
    db.refresh(offering)
    return _offering_out(offering)


@router.delete("/offerings/{offering_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_offering(
    offering_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    # Rezerwacje zostają (offering_id -> NULL). Żeby tylko ukryć usługę przed asystentem, wystarczy is_active=False.
    db.delete(_get_owned_offering(db, current_user, offering_id))
    db.commit()
