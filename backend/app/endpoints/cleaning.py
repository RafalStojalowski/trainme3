from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session as DbSession

from app.core import cleaning
from app.core.modules import CLEANING
from app.database import get_db
from app.endpoints.deps import get_current_cleaning_user, require_module
from app.models import User
from app.schemas import CleaningEntryOut, CleaningRoomOut, CleaningScheduleItem, PathId

router = APIRouter(prefix="/api/cleaning", tags=["cleaning"], dependencies=[Depends(require_module(CLEANING))])


@router.get("/rooms", response_model=list[CleaningRoomOut])
def list_rooms(current_user: User = Depends(get_current_cleaning_user), db: DbSession = Depends(get_db)):
    return cleaning.list_rooms(db, current_user)


@router.post("/rooms/{room_id}/clean", response_model=CleaningRoomOut)
def mark_room_cleaned(
    room_id: PathId,
    current_user: User = Depends(get_current_cleaning_user),
    db: DbSession = Depends(get_db),
):
    return cleaning.mark_room_cleaned(db, current_user, room_id)


@router.get("/history", response_model=list[CleaningEntryOut])
def list_history(current_user: User = Depends(get_current_cleaning_user), db: DbSession = Depends(get_db)):
    return cleaning.list_history(db, current_user)


@router.delete("/history/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def undo_cleaning(
    entry_id: PathId,
    current_user: User = Depends(get_current_cleaning_user),
    db: DbSession = Depends(get_db),
):
    cleaning.undo_cleaning(db, current_user, entry_id)


@router.get("/schedule", response_model=list[CleaningScheduleItem])
def get_schedule(current_user: User = Depends(get_current_cleaning_user), db: DbSession = Depends(get_db)):
    return cleaning.get_schedule(db, current_user)
