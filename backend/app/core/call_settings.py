from sqlalchemy.orm import Session as DbSession

from app.core.modules import load_workspace
from app.core.voice.prompt import default_call_intro
from app.models import User
from app.schemas import CallSettingsOut, CallSettingsUpdate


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


def get_call_settings(db: DbSession, user: User):
    return _settings_out(db, user)


def update_call_settings(db: DbSession, user: User, payload: CallSettingsUpdate):
    intro = payload.call_intro.strip()
    # Tekst domyślny przechowujemy jako NULL - dzięki temu przyszłe zmiany domyślnego brzmienia obejmą to konto.
    user.call_intro = None if intro == _default_intro(db, user) else intro
    user.handoff_number = payload.handoff_number
    db.commit()
    db.refresh(user)
    return _settings_out(db, user)
