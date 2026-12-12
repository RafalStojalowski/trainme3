from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session as DbSession

from app.core import offerings
from app.core.modules import VENUES
from app.database import get_db
from app.endpoints.deps import get_current_manager, get_current_viewer, require_module
from app.models import User
from app.schemas import OfferingOut, OfferingWrite, PathId

router = APIRouter(prefix="/api", tags=["offerings"], dependencies=[Depends(require_module(VENUES))])


@router.get("/locations/{location_id}/offerings", response_model=list[OfferingOut])
def list_offerings(
    location_id: PathId,
    current_user: User = Depends(get_current_viewer),
    db: DbSession = Depends(get_db),
):
    return offerings.list_offerings(db, current_user, location_id)


@router.post("/locations/{location_id}/offerings", response_model=OfferingOut, status_code=status.HTTP_201_CREATED)
def create_offering(
    location_id: PathId,
    payload: OfferingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return offerings.create_offering(db, current_user, location_id, payload)


@router.put("/offerings/{offering_id}", response_model=OfferingOut)
def update_offering(
    offering_id: PathId,
    payload: OfferingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return offerings.update_offering(db, current_user, offering_id, payload)


@router.delete("/offerings/{offering_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_offering(
    offering_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    offerings.delete_offering(db, current_user, offering_id)
