from sqlalchemy.orm import Session as DbSession

from app.core.assistants import account_assistant
from app.core.modules import load_workspace
from app.core.voice.intro_check import ensure_compliant_intro
from app.core.voice.prompt import call_intro_for, default_call_intro
from app.models import User
from app.schemas import CallSettingsOut, CallSettingsUpdate


def _settings_out(db: DbSession, user: User) -> CallSettingsOut:
    record_calls = load_workspace(db, user.id).record_calls
    # Bez nagrywania (np. gabinety) domyślny wstęp nie może zapowiadać nagrania.
    default = default_call_intro(record_calls)
    intro = call_intro_for(db, account_assistant(db, user))
    return CallSettingsOut(
        call_intro=intro,
        default_call_intro=default,
        is_default=intro == default,
        handoff_number=user.handoff_number,
        record_calls=record_calls,
    )


def get_call_settings(db: DbSession, user: User):
    return _settings_out(db, user)


def update_call_settings(db: DbSession, user: User, payload: CallSettingsUpdate):
    intro = payload.call_intro.strip()
    current = _settings_out(db, user)
    # Tekst domyślny zawiera wymagane informacje, a zmiana samego numeru przekierowania nie dotyczy powitania.
    if intro not in (current.call_intro, current.default_call_intro):
        ensure_compliant_intro(intro, current.record_calls)
    # Tekst domyślny przechowujemy jako NULL - dzięki temu przyszłe zmiany domyślnego brzmienia obejmą to konto.
    user.call_intro = None if intro == current.default_call_intro else intro
    # Dawne osobne powitanie jest już częścią zapisanego tekstu.
    account_assistant(db, user).greeting = ""
    user.handoff_number = payload.handoff_number
    db.commit()
    db.refresh(user)
    return _settings_out(db, user)
