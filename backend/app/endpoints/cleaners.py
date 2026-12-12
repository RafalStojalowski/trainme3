from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from app.core import cleaners
from app.core.modules import CLEANING
from app.database import get_db
from app.endpoints.deps import get_current_manager, require_module
from app.models import User
from app.schemas import CleanerLocationsUpdate, CleanerOut, PathId

# Pracodawca (klient lub administrator) decyduje, które jego budynki sprząta dana osoba.
# Same konta sprzątających i ich przypisanie do pracodawcy tworzy administrator (app/core/admin.py).
router = APIRouter(prefix="/api/cleaners", tags=["cleaners"], dependencies=[Depends(require_module(CLEANING))])


@router.get("", response_model=list[CleanerOut])
def list_cleaners(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return cleaners.list_cleaners(db, current_user)


@router.put("/{cleaner_id}/locations", response_model=CleanerOut)
def set_cleaner_locations(
    cleaner_id: PathId,
    payload: CleanerLocationsUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return cleaners.set_cleaner_locations(db, current_user, cleaner_id, payload)
