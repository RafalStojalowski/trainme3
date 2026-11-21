from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session as DbSession

from app.auth import get_current_manager
from app.database import get_db
from app.models import Location, User, cleaner_locations
from app.modules import CLEANING, require_module
from app.roles import ROOM_CLEANER
from app.schemas import CleanerLocationsUpdate, CleanerOut, PathId

# Pracodawca (klient lub administrator) decyduje, które jego budynki sprząta dana osoba.
# Same konta sprzątających i ich przypisanie do pracodawcy tworzy administrator (app/admin.py).
router = APIRouter(prefix="/api/cleaners", tags=["cleaners"], dependencies=[Depends(require_module(CLEANING))])


def _cleaner_out(db: DbSession, cleaner: User) -> CleanerOut:
    location_ids = db.scalars(
        select(cleaner_locations.c.location_id)
        .where(cleaner_locations.c.cleaner_id == cleaner.id)
        .order_by(cleaner_locations.c.location_id)
    ).all()
    return CleanerOut(
        id=cleaner.id,
        email=cleaner.email,
        full_name=cleaner.full_name,
        all_locations=cleaner.cleans_all_locations,
        location_ids=list(location_ids),
    )


@router.get("", response_model=list[CleanerOut])
def list_cleaners(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    cleaners = db.scalars(
        select(User)
        .where(User.role == ROOM_CLEANER, User.employer_id == current_user.id)
        .order_by(User.full_name, User.id)
    ).all()
    return [_cleaner_out(db, cleaner) for cleaner in cleaners]


@router.put("/{cleaner_id}/locations", response_model=CleanerOut)
def set_cleaner_locations(
    cleaner_id: PathId,
    payload: CleanerLocationsUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    cleaner = db.scalar(
        select(User).where(
            User.id == cleaner_id, User.role == ROOM_CLEANER, User.employer_id == current_user.id
        )
    )
    if not cleaner:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Cleaner not found")

    location_ids = [] if payload.all_locations else sorted(set(payload.location_ids))
    if not payload.all_locations:
        if not location_ids:
            raise HTTPException(status_code=422, detail="Select at least one location")
        owned = set(
            db.scalars(
                select(Location.id).where(Location.user_id == current_user.id, Location.id.in_(location_ids))
            )
        )
        # Nie da się przypisać sprzątającego do cudzego budynku.
        if owned != set(location_ids):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")

    db.execute(delete(cleaner_locations).where(cleaner_locations.c.cleaner_id == cleaner.id))
    if location_ids:
        db.execute(
            insert(cleaner_locations),
            [{"cleaner_id": cleaner.id, "location_id": location_id} for location_id in location_ids],
        )
    cleaner.cleans_all_locations = payload.all_locations
    db.commit()
    return _cleaner_out(db, cleaner)
