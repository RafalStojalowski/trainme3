from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session as DbSession

from app.core import bookings
from app.core.modules import RESERVATIONS
from app.database import get_db
from app.endpoints.deps import get_current_manager, get_current_viewer, require_module
from app.models import User
from app.schemas import MAX_DB_ID, BookingDetailOut, BookingWrite, FreeSlotOut, PathId

router = APIRouter(prefix="/api", tags=["bookings"])


@router.get("/bookings", response_model=list[BookingDetailOut], dependencies=[Depends(require_module(RESERVATIONS))])
def list_bookings(current_user: User = Depends(get_current_viewer), db: DbSession = Depends(get_db)):
    return bookings.list_bookings(db, current_user)


@router.post(
    "/bookings",
    response_model=BookingDetailOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_module(RESERVATIONS))],
)
def create_booking(
    payload: BookingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return bookings.create_booking(db, current_user, payload)


@router.post(
    "/bookings/{booking_id}/confirm",
    response_model=BookingDetailOut,
    dependencies=[Depends(require_module(RESERVATIONS))],
)
def confirm_booking(
    booking_id: PathId,
    payload: BookingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return bookings.confirm_booking(db, current_user, booking_id, payload)


@router.delete(
    "/bookings/{booking_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_module(RESERVATIONS))],
)
def reject_booking(
    booking_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    bookings.reject_booking(db, current_user, booking_id)


@router.patch(
    "/bookings/{booking_id}", response_model=BookingDetailOut, dependencies=[Depends(require_module(RESERVATIONS))]
)
def update_booking(
    booking_id: PathId,
    payload: BookingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return bookings.update_booking(db, current_user, booking_id, payload)


@router.get("/free-slots", response_model=list[FreeSlotOut], dependencies=[Depends(require_module(RESERVATIONS))])
def list_free_slots(
    location_id: int = Query(ge=1, le=MAX_DB_ID),
    day: date = Query(),
    party_size: int | None = Query(default=None, ge=1, le=50),
    offering_id: int | None = Query(default=None, ge=1, le=MAX_DB_ID),
    resource_id: int | None = Query(default=None, ge=1, le=MAX_DB_ID),
    current_user: User = Depends(get_current_viewer),
    db: DbSession = Depends(get_db),
):
    return bookings.list_free_slots(db, current_user, location_id, day, party_size, offering_id, resource_id)
