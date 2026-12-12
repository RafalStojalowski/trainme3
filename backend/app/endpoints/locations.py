from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session as DbSession

from app.core import locations
from app.core.modules import CLEANING, VENUES
from app.database import get_db
from app.endpoints.deps import get_current_manager, get_current_viewer, require_module
from app.models import User
from app.schemas import (
    LocationCreate,
    LocationDetailOut,
    LocationOut,
    PathId,
    ResourceActiveUpdate,
    ResourceCreate,
    ResourceOption,
    ResourceOut,
    RoomCleaningStateUpdate,
)

router = APIRouter(prefix="/api", tags=["locations"])


@router.get("/locations", response_model=list[LocationOut], dependencies=[Depends(require_module(VENUES))])
def list_locations(current_user: User = Depends(get_current_viewer), db: DbSession = Depends(get_db)):
    return locations.list_locations(db, current_user)


@router.post("/locations", response_model=LocationOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_module(VENUES))])
def create_location(
    payload: LocationCreate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return locations.create_location(db, current_user, payload)


@router.get("/locations/{location_id}", response_model=LocationDetailOut, dependencies=[Depends(require_module(VENUES))])
def get_location_detail(
    location_id: PathId,
    current_user: User = Depends(get_current_viewer),
    db: DbSession = Depends(get_db),
):
    return locations.get_location_detail(db, current_user, location_id)


@router.put("/locations/{location_id}", response_model=LocationDetailOut, dependencies=[Depends(require_module(VENUES))])
def update_location(
    location_id: PathId,
    payload: LocationCreate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return locations.update_location(db, current_user, location_id, payload)


@router.post(
    "/locations/{location_id}/resources",
    response_model=ResourceOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_module(VENUES))],
)
def create_resource(
    location_id: PathId,
    payload: ResourceCreate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return locations.create_resource(db, current_user, location_id, payload)


@router.put("/resources/{resource_id}", response_model=ResourceOut, dependencies=[Depends(require_module(VENUES))])
def update_resource(
    resource_id: PathId,
    payload: ResourceCreate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return locations.update_resource(db, current_user, resource_id, payload)


@router.patch(
    "/resources/{resource_id}/active", response_model=ResourceOut, dependencies=[Depends(require_module(VENUES))]
)
def set_resource_active(
    resource_id: PathId,
    payload: ResourceActiveUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return locations.set_resource_active(db, current_user, resource_id, payload)


@router.put(
    "/resources/{resource_id}/cleaning", response_model=ResourceOut, dependencies=[Depends(require_module(CLEANING))]
)
def set_resource_cleaning_state(
    resource_id: PathId,
    payload: RoomCleaningStateUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return locations.set_resource_cleaning_state(db, current_user, resource_id, payload)


@router.delete(
    "/resources/{resource_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_module(VENUES))]
)
def delete_resource(
    resource_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    locations.delete_resource(db, current_user, resource_id)


@router.get("/resources", response_model=list[ResourceOption], dependencies=[Depends(require_module(VENUES))])
def list_resources(current_user: User = Depends(get_current_viewer), db: DbSession = Depends(get_db)):
    return locations.list_resources(db, current_user)
