from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from app.core import business
from app.core.modules import VENUES
from app.database import get_db
from app.endpoints.deps import get_current_manager, get_current_viewer, require_module
from app.models import User
from app.schemas import BusinessProfile, BusinessProfileOut, LocationDetails, LocationDetailsOut, PathId

router = APIRouter(prefix="/api", tags=["business"])


@router.get("/business-profile", response_model=BusinessProfileOut)
def get_business_profile(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return business.get_business_profile(db, current_user)


@router.put("/business-profile", response_model=BusinessProfileOut)
def update_business_profile(
    payload: BusinessProfile,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return business.update_business_profile(db, current_user, payload)


@router.get(
    "/locations/{location_id}/details",
    response_model=LocationDetailsOut,
    dependencies=[Depends(require_module(VENUES))],
)
def get_location_details(
    location_id: PathId,
    current_user: User = Depends(get_current_viewer),
    db: DbSession = Depends(get_db),
):
    return business.get_location_details(db, current_user, location_id)


@router.put(
    "/locations/{location_id}/details",
    response_model=LocationDetailsOut,
    dependencies=[Depends(require_module(VENUES))],
)
def update_location_details(
    location_id: PathId,
    payload: LocationDetails,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return business.update_location_details(db, current_user, location_id, payload)
