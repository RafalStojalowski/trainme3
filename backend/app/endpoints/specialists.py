from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session as DbSession

from app.core import specialists
from app.core.modules import VENUES
from app.database import get_db
from app.endpoints.deps import get_current_manager, get_current_viewer, require_module
from app.models import User
from app.schemas import PathId, SpecialistOut, SpecialistWrite

router = APIRouter(prefix="/api/specialists", tags=["specialists"], dependencies=[Depends(require_module(VENUES))])


@router.get("", response_model=list[SpecialistOut])
def list_specialists(current_user: User = Depends(get_current_viewer), db: DbSession = Depends(get_db)):
    return specialists.list_specialists(db, current_user)


@router.post("", response_model=SpecialistOut, status_code=status.HTTP_201_CREATED)
def create_specialist(
    payload: SpecialistWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return specialists.create_specialist(db, current_user, payload)


@router.put("/{specialist_id}", response_model=SpecialistOut)
def update_specialist(
    specialist_id: PathId,
    payload: SpecialistWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return specialists.update_specialist(db, current_user, specialist_id, payload)
