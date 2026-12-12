from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from app.core import call_settings
from app.database import get_db
from app.endpoints.deps import get_current_manager
from app.models import User
from app.schemas import CallSettingsOut, CallSettingsUpdate

# Ustawienia wspólne dla wszystkich asystentów konta: początek rozmowy i przekierowanie do człowieka.
router = APIRouter(prefix="/api/call-settings", tags=["call-settings"])


@router.get("", response_model=CallSettingsOut)
def get_call_settings(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return call_settings.get_call_settings(db, current_user)


@router.put("", response_model=CallSettingsOut)
def update_call_settings(
    payload: CallSettingsUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return call_settings.update_call_settings(db, current_user, payload)
