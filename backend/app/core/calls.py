import datetime
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core.bookings import booking_details, save_new_booking
from app.core.call_stats import resolve_outcome, user_texts
from app.core.errors import NotFoundError
from app.core.usage import ensure_client_usage
from app.core.voice.recordings import RECORDINGS_DIR
from app.models import Assistant, Call, User
from app.schemas import BookingDetailOut, BookingWrite, CallOut, LiveCallOut

CALLS_LIMIT = 500
LIVE_CALLS_LIMIT = 50
# Rozmowa „w toku” starsza niż to jest pozostałością po przerwanym workerze - nie pokazujemy jej na żywo.
LIVE_CALL_MAX_AGE = datetime.timedelta(hours=3)


def as_utc(value: datetime.datetime | None) -> datetime.datetime | None:
    # W bazie czasy są zapisane jako UTC bez strefy; dopisujemy ją, by frontend pokazał czas lokalny.
    return value.replace(tzinfo=datetime.timezone.utc) if value else None


def _recording_path(call: Call):
    if not call.recording_file:
        return None
    # Tylko sama nazwa pliku - nic spoza katalogu nagrań nie może zostać odczytane.
    path = RECORDINGS_DIR / call.recording_file.replace("\\", "/").split("/")[-1]
    return path if path.is_file() else None


def get_owned_call(db: DbSession, user: User, call_id: int) -> Call:
    call = db.scalar(select(Call).where(Call.id == call_id, Call.user_id == user.id))
    if not call:
        raise NotFoundError("Call not found")
    return call


def list_calls(db: DbSession, user: User):
    ensure_client_usage(db, user)

    rows = db.execute(
        select(Call, Assistant.name)
        .outerjoin(Assistant, Call.assistant_id == Assistant.id)
        .where(Call.user_id == user.id)
        .order_by(Call.started_at.desc())
        .limit(CALLS_LIMIT)
    ).all()

    by_call: dict[int, list[BookingDetailOut]] = {}
    for booking in booking_details(db, user, from_calls=True):
        by_call.setdefault(booking.call_id, []).append(booking)

    def outcome_of(call: Call) -> tuple[str | None, str | None]:
        return resolve_outcome(call, bool(by_call.get(call.id)), len(user_texts(call.transcript)))

    return [
        CallOut(
            outcome=outcome_of(call)[0],
            failure_reason=outcome_of(call)[1],
            id=call.id,
            assistant_id=call.assistant_id,
            assistant_name=assistant_name,
            caller_number=call.caller_number,
            status=call.status,
            started_at=as_utc(call.started_at),
            ended_at=as_utc(call.ended_at),
            duration_seconds=call.duration_seconds,
            transcript=json.loads(call.transcript),
            has_recording=_recording_path(call) is not None,
            bookings=by_call.get(call.id, []),
        )
        for call, assistant_name in rows
    ]


def list_live_calls(db: DbSession, user: User):
    """Rozmowy prowadzone w tej chwili, z bieżącą transkrypcją (zapisuje ją worker głosowy)."""
    cutoff = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - LIVE_CALL_MAX_AGE
    calls = db.scalars(
        select(Call)
        .where(Call.user_id == user.id, Call.status == "in_progress", Call.started_at >= cutoff)
        .order_by(Call.started_at.desc())
        .limit(LIVE_CALLS_LIMIT)
    ).all()
    return [
        LiveCallOut(
            id=call.id,
            caller_number=call.caller_number,
            started_at=as_utc(call.started_at),
            # Rozmowa próbna z przeglądarki (app/core/voice/test_calls.py) - bez numeru dzwoniącego.
            is_test=call.room_name.startswith("test-"),
            transcript=json.loads(call.transcript),
        )
        for call in calls
    ]


def get_recording(db: DbSession, user: User, call_id: int) -> Path:
    path = _recording_path(get_owned_call(db, user, call_id))
    if not path:
        raise NotFoundError("Recording not found")
    return path


def create_booking_from_call(db: DbSession, user: User, call_id: int, payload: BookingWrite):
    """Rezerwacja dopisana przez właściciela na podstawie rozmowy - od razu potwierdzona."""
    call = get_owned_call(db, user, call_id)
    booking_id = save_new_booking(db, user, payload, assistant_id=call.assistant_id, call_id=call.id)
    return booking_details(db, user, booking_id)[0]
