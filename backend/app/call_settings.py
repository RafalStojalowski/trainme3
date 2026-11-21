from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from app.auth import get_current_manager
from app.database import get_db
from app.models import User
from app.modules import load_workspace
from app.schemas import CallSettingsOut, CallSettingsUpdate
from app.voice.prompt import default_call_intro

# Ustawienia wspólne dla wszystkich asystentów konta: początek rozmowy i przekierowanie do człowieka.
router = APIRouter(prefix="/api/call-settings", tags=["call-settings"])


def _default_intro(db: DbSession, user: User) -> str:
    # Bez nagrywania (np. gabinety) domyślny wstęp nie może zapowiadać nagrania.
    return default_call_intro(load_workspace(db, user.id).record_calls)


def _settings_out(db: DbSession, user: User) -> CallSettingsOut:
    default = _default_intro(db, user)
    intro = (user.call_intro or "").strip() or default
    return CallSettingsOut(
        call_intro=intro,
        default_call_intro=default,
        is_default=intro == default,
        handoff_number=user.handoff_number,
    )


@router.get("", response_model=CallSettingsOut)
def get_call_settings(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return _settings_out(db, current_user)


@router.put("", response_model=CallSettingsOut)
def update_call_settings(
    payload: CallSettingsUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    intro = payload.call_intro.strip()
    # Tekst domyślny przechowujemy jako NULL - dzięki temu przyszłe zmiany domyślnego brzmienia obejmą to konto.
    current_user.call_intro = None if intro == _default_intro(db, current_user) else intro
    current_user.handoff_number = payload.handoff_number
    db.commit()
    db.refresh(current_user)
    return _settings_out(db, current_user)
