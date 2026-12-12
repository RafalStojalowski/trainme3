from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session as DbSession

from app.core.errors import InvalidInputError, NotFoundError
from app.core.roles import ROOM_CLEANER
from app.models import Location, User, cleaner_locations
from app.schemas import CleanerLocationsUpdate, CleanerOut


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


def list_cleaners(db: DbSession, user: User):
    cleaners = db.scalars(
        select(User)
        .where(User.role == ROOM_CLEANER, User.employer_id == user.id)
        .order_by(User.full_name, User.id)
    ).all()
    return [_cleaner_out(db, cleaner) for cleaner in cleaners]


def set_cleaner_locations(db: DbSession, user: User, cleaner_id: int, payload: CleanerLocationsUpdate):
    cleaner = db.scalar(
        select(User).where(
            User.id == cleaner_id, User.role == ROOM_CLEANER, User.employer_id == user.id
        )
    )
    if not cleaner:
        raise NotFoundError("Cleaner not found")

    location_ids = [] if payload.all_locations else sorted(set(payload.location_ids))
    if not payload.all_locations:
        if not location_ids:
            raise InvalidInputError("Select at least one location")
        owned = set(
            db.scalars(
                select(Location.id).where(Location.user_id == user.id, Location.id.in_(location_ids))
            )
        )
        # Nie da się przypisać sprzątającego do cudzego budynku.
        if owned != set(location_ids):
            raise NotFoundError("Location not found")

    db.execute(delete(cleaner_locations).where(cleaner_locations.c.cleaner_id == cleaner.id))
    if location_ids:
        db.execute(
            insert(cleaner_locations),
            [{"cleaner_id": cleaner.id, "location_id": location_id} for location_id in location_ids],
        )
    cleaner.cleans_all_locations = payload.all_locations
    db.commit()
    return _cleaner_out(db, cleaner)
