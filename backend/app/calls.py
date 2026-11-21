import datetime
import json

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.assistants import _booking_details, ensure_client_usage, save_new_booking
from app.auth import get_current_manager
from app.database import get_db
from app.models import Assistant, Call, User
from app.modules import RESERVATIONS, require_module
from app.call_stats import resolve_outcome, user_texts
from app.schemas import BookingDetailOut, BookingWrite, CallOut, LiveCallOut, PathId
from app.voice.recordings import RECORDINGS_DIR

# Podsumowania rozmów asystentów: lista rozmów z transkrypcją, nagraniem i rezerwacjami do potwierdzenia.
router = APIRouter(prefix="/api/calls", tags=["calls"])

CALLS_LIMIT = 500
LIVE_CALLS_LIMIT = 50
# Rozmowa „w toku” starsza niż to jest pozostałością po przerwanym workerze - nie pokazujemy jej na żywo.
LIVE_CALL_MAX_AGE = datetime.timedelta(hours=3)


def _as_utc(value: datetime.datetime | None) -> datetime.datetime | None:
    # W bazie czasy są zapisane jako UTC bez strefy; dopisujemy ją, by frontend pokazał czas lokalny.
    return value.replace(tzinfo=datetime.timezone.utc) if value else None


def _recording_path(call: Call):
    if not call.recording_file:
        return None
    # Tylko sama nazwa pliku - nic spoza katalogu nagrań nie może zostać odczytane.
    path = RECORDINGS_DIR / call.recording_file.replace("\\", "/").split("/")[-1]
    return path if path.is_file() else None


def _get_owned_call(db: DbSession, user: User, call_id: int) -> Call:
    call = db.scalar(select(Call).where(Call.id == call_id, Call.user_id == user.id))
    if not call:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    return call


@router.get("", response_model=list[CallOut])
def list_calls(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    ensure_client_usage(db, current_user)

    rows = db.execute(
        select(Call, Assistant.name)
        .outerjoin(Assistant, Call.assistant_id == Assistant.id)
        .where(Call.user_id == current_user.id)
        .order_by(Call.started_at.desc())
        .limit(CALLS_LIMIT)
    ).all()

    by_call: dict[int, list[BookingDetailOut]] = {}
    for booking in _booking_details(db, current_user, from_calls=True):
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
            started_at=_as_utc(call.started_at),
            ended_at=_as_utc(call.ended_at),
            duration_seconds=call.duration_seconds,
            transcript=json.loads(call.transcript),
            has_recording=_recording_path(call) is not None,
            bookings=by_call.get(call.id, []),
        )
        for call, assistant_name in rows
    ]


@router.get("/live", response_model=list[LiveCallOut])
def list_live_calls(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    """Rozmowy prowadzone w tej chwili, z bieżącą transkrypcją (zapisuje ją worker głosowy)."""
    cutoff = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - LIVE_CALL_MAX_AGE
    calls = db.scalars(
        select(Call)
        .where(Call.user_id == current_user.id, Call.status == "in_progress", Call.started_at >= cutoff)
        .order_by(Call.started_at.desc())
        .limit(LIVE_CALLS_LIMIT)
    ).all()
    return [
        LiveCallOut(
            id=call.id,
            caller_number=call.caller_number,
            started_at=_as_utc(call.started_at),
            # Rozmowa próbna z przeglądarki (app/voice/router.py) - bez numeru dzwoniącego.
            is_test=call.room_name.startswith("test-"),
            transcript=json.loads(call.transcript),
        )
        for call in calls
    ]


@router.get("/{call_id}/recording")
def get_recording(
    call_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    path = _recording_path(_get_owned_call(db, current_user, call_id))
    if not path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recording not found")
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
    """Rezerwacja dopisana przez właściciela na podstawie rozmowy - od razu potwierdzona."""
    call = _get_owned_call(db, current_user, call_id)
    booking_id = save_new_booking(db, current_user, payload, assistant_id=call.assistant_id, call_id=call.id)
    return _booking_details(db, current_user, booking_id)[0]
