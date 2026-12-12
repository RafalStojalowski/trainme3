from fastapi import APIRouter, Depends, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session as DbSession

from app.core import calls
from app.core.modules import RESERVATIONS
from app.database import get_db
from app.endpoints.deps import get_current_manager, get_current_viewer, require_module
from app.models import User
from app.schemas import BookingDetailOut, BookingWrite, CallOut, LiveCallOut, PathId

# Podsumowania rozmów asystentów: lista rozmów z transkrypcją, nagraniem i rezerwacjami do potwierdzenia.
router = APIRouter(prefix="/api/calls", tags=["calls"])


@router.get("", response_model=list[CallOut])
def list_calls(current_user: User = Depends(get_current_viewer), db: DbSession = Depends(get_db)):
    return calls.list_calls(db, current_user)


@router.get("/live", response_model=list[LiveCallOut])
def list_live_calls(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return calls.list_live_calls(db, current_user)


@router.get("/{call_id}/recording")
def get_recording(
    call_id: PathId,
    current_user: User = Depends(get_current_viewer),
    db: DbSession = Depends(get_db),
):
    path = calls.get_recording(db, current_user, call_id)
    return FileResponse(path, media_type="audio/ogg", filename=path.name)


@router.post(
    "/{call_id}/bookings",
    response_model=BookingDetailOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_module(RESERVATIONS))],
)
def create_booking_from_call(
    call_id: PathId,
    payload: BookingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return calls.create_booking_from_call(db, current_user, call_id, payload)
