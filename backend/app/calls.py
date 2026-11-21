import datetime
import json

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session as DbSession

from app.assistants import _booking_details, _ensure_demo_data, save_new_booking
from app.auth import get_current_manager
from app.database import get_db
from app.models import Assistant, Booking, Call, Location, Resource, User
from app.modules import RESERVATIONS, require_module
from app.call_stats import resolve_outcome, user_texts
from app.schemas import BookingDetailOut, BookingWrite, CallOut, LiveCallOut, PathId
from app.voice.prompt import DEFAULT_CALL_INTRO, DEFAULT_FOLLOW_UP
from app.venue_types import ACCOMMODATION, stay_bounds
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


def _free_room(db: DbSession, user: User, check_in: datetime.date, check_out: datetime.date):
    busy = Booking.overlapping(Resource.id, *stay_bounds(check_in, check_out))
    return db.execute(
        select(Resource, Location.name)
        .join(Location, Resource.location_id == Location.id)
        .where(
            Location.user_id == user.id,
            Location.venue_type == ACCOMMODATION,
            Resource.is_active.is_(True),
            Resource.is_whole_location.is_(False),
            ~busy.exists(),
        )
        .order_by(Resource.id)
        .limit(1)
    ).first()


OPENING = f"{DEFAULT_CALL_INTRO} {DEFAULT_FOLLOW_UP}"

# Przykładowe rozmowy: (indeks, dni temu, godzina, minuta, sekundy, asystent, wynik, powód, rodzaj).
# Godziny skupione rano (9-12) i wieczorem (17-19), żeby wykres godzin szczytu coś pokazywał.
DEMO_CALLS = [
    (0, 0, 8, 20, 164, 0, "booked", None, "booking"),
    (1, 1, 17, 35, 71, 1, "info", None, "parking"),
    (2, 2, 10, 5, 38, 2, "info", None, "checkin"),
    (3, 0, 9, 12, 142, 0, "booked", None, "booking"),
    (4, 1, 9, 40, 58, 1, "info", None, "meals"),
    (5, 1, 11, 5, 187, 0, "booked", None, "booking"),
    (6, 2, 18, 22, 96, 1, "handoff", None, "handoff"),
    (7, 2, 10, 47, 33, 0, "failed", "no_availability", "no_availability"),
    (8, 3, 17, 15, 74, 1, "info", None, "checkin"),
    (9, 3, 12, 30, 121, 0, "info", None, "prices"),
    (10, 4, 18, 5, 15, 1, "failed", "no_speech", "silent"),
    (11, 5, 10, 20, 158, 0, "booked", None, "booking"),
    (12, 6, 19, 40, 83, 1, "failed", "not_completed", "price_only"),
    (13, 7, 11, 55, 66, 0, "info", None, "parking"),
    (14, 8, 9, 15, 0, 1, "failed", "assistant_offline", "rejected"),
    (15, 9, 17, 50, 134, 0, "booked", None, "booking"),
    (16, 10, 10, 35, 49, 1, "info", None, "location"),
    (17, 11, 18, 30, 112, 0, "handoff", None, "handoff"),
    (18, 12, 11, 10, 91, 1, "info", None, "payments"),
    (19, 13, 9, 50, 77, 0, "info", None, "pets"),
]

DEMO_GUESTS = ["Joanna Malinowska", "Piotr Sadowski", "Ewa Krawczyk", "Marcin Olszewski", "Karolina Duda", "Adam Pietrzak"]

# Wypowiedzi rozmówcy i odpowiedzi asystenta dla rodzajów rozmów bez rezerwacji.
DEMO_DIALOGS = {
    "parking": [
        "Dzień dobry, czy przy obiekcie jest parking i czy można przyjechać z psem?",
        "Tego niestety nie mam w swoich informacjach. Proponuję kontakt bezpośrednio z obiektem.",
        "Dobrze, dziękuję.",
        "Dziękuję za telefon, do usłyszenia!",
    ],
    "checkin": [
        "Chciałem tylko zapytać, od której godziny jest zameldowanie.",
        "Nie mam tej informacji, proszę o kontakt z obiektem. Czy mogę pomóc w rezerwacji?",
        "Nie, dziękuję, to wszystko.",
    ],
    "meals": [
        "Czy w cenie jest śniadanie?",
        "Nie mam informacji o wyżywieniu. Mogę podać cenę pokoju za noc, jeśli to pomoże.",
        "Nie trzeba, dziękuję.",
    ],
    "prices": [
        "Ile kosztuje apartament rodzinny za noc?",
        "Apartament Rodzinny kosztuje czterysta osiemdziesiąt złotych za noc. Czy chce Pan zarezerwować?",
        "Jeszcze się zastanowię, dziękuję.",
    ],
    "location": [
        "Jak najłatwiej dojechać do obiektu od strony dworca?",
        "Nie mam szczegółów dojazdu, podam tylko adres obiektu. Czy to wystarczy?",
        "Tak, dziękuję.",
    ],
    "payments": [
        "Czy mogę zapłacić kartą i dostać fakturę?",
        "Nie mam informacji o formach płatności, proszę o kontakt z obiektem.",
        "Rozumiem, dziękuję.",
    ],
    "pets": [
        "Dzień dobry, czy mogę zabrać psa?",
        "Nie mam tej informacji w systemie. Zachęcam do kontaktu bezpośrednio z obiektem.",
        "Dobrze, zadzwonię.",
    ],
    "handoff": [
        "Chciałbym porozmawiać z właścicielem w sprawie większej grupy.",
        "Rozumiem, łączę z pracownikiem obiektu. Proszę chwilę poczekać.",
    ],
    "no_availability": [
        "Szukam pokoju dla dwóch osób na pierwszy weekend listopada.",
        "Niestety w tym terminie nie mam wolnych pokoi. Czy mogę sprawdzić inny termin?",
        "Nie, dziękuję, w takim razie do widzenia.",
    ],
    "price_only": [
        "Chciałbym zarezerwować pokój na przyszły piątek, dla dwóch osób.",
        "W piątek wolny jest Pokój Comfort za trzysta dwadzieścia złotych za noc. Czy rezerwować?",
        "Zadzwonię jeszcze raz za chwilę.",
    ],
}


def _ensure_demo_calls(db: DbSession, user: User) -> None:
    """Przykładowe rozmowy dla konta, które nie ma jeszcze żadnej prawdziwej rozmowy.

    Bez nagrań (nie da się ich wygenerować). Uzupełnia tylko brakujące przykłady, więc można wywołać wielokrotnie.
    Pierwsza rozmowa ma rezerwację czekającą na potwierdzenie, pozostałe z rezerwacjami - potwierdzone.
    """
    real_calls = db.scalar(
        select(func.count(Call.id)).where(Call.user_id == user.id, Call.room_name.not_like("demo-%"))
    )
    if real_calls:
        return
    assistants = db.scalars(select(Assistant).where(Assistant.user_id == user.id).order_by(Assistant.id)).all()
    if not assistants:
        return

    existing = set(db.scalars(select(Call.room_name).where(Call.user_id == user.id, Call.room_name.like("demo-%"))))
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    today = datetime.date.today()
    local_tz = datetime.datetime.now().astimezone().tzinfo
    added = False

    def turns(*lines: str) -> str:
        roles = ("assistant", "user")
        return json.dumps(
            [{"role": roles[index % 2], "text": text} for index, text in enumerate([OPENING, *lines])],
            ensure_ascii=False,
        )

    for index, days_ago, hour, minute, seconds, assistant_index, outcome, reason, kind in DEMO_CALLS:
        room_name = f"demo-{user.id}-{index}"
        if room_name in existing:
            continue

        started = (
            datetime.datetime.combine(today - datetime.timedelta(days=days_ago), datetime.time(hour, minute))
            .replace(tzinfo=local_tz)
            .astimezone(datetime.timezone.utc)
            .replace(tzinfo=None)
        )
        if started > now:
            started -= datetime.timedelta(days=1)

        assistant = assistants[assistant_index % len(assistants)]
        reservation = None

        if kind == "booking":
            check_in = today + datetime.timedelta(days=30 + index * 4)
            check_out = check_in + datetime.timedelta(days=2 + index % 3)
            free = _free_room(db, user, check_in, check_out)
            if not free:
                continue
            room, location_name = free
            guest = DEMO_GUESTS[index % len(DEMO_GUESTS)]
            nights = (check_out - check_in).days
            transcript = turns(
                f"Dzień dobry, szukam noclegu dla dwóch osób od {check_in.strftime('%d.%m')} na {nights} noce.",
                f"Sprawdzam. W obiekcie {location_name} wolny jest {room.name}, "
                f"{round(room.price * nights)} złotych za cały pobyt. Czy rezerwować?",
                f"Tak, poproszę. Na nazwisko {guest}.",
                f"Powtarzam: {room.name} w obiekcie {location_name}, od {check_in.strftime('%d.%m')} "
                f"do {check_out.strftime('%d.%m')}, {guest}. Czy wszystko się zgadza?",
                "Tak, zgadza się.",
                "Rezerwacja została przyjęta, termin jest zablokowany, a obiekt jeszcze ją potwierdzi. Do usłyszenia!",
            )
            reservation = (room, guest, check_in, check_out)
        elif kind == "rejected":
            transcript = "[]"
        elif kind == "silent":
            transcript = json.dumps([{"role": "assistant", "text": OPENING}], ensure_ascii=False)
        else:
            transcript = turns(*DEMO_DIALOGS[kind])

        call = Call(
            user_id=user.id,
            assistant_id=assistant.id,
            room_name=room_name,
            caller_number=f"+4860{index:02d}1{index:02d}2{index:02d}"[:12],
            status="rejected" if kind == "rejected" else "completed",
            started_at=started,
            ended_at=started + datetime.timedelta(seconds=seconds),
            duration_seconds=seconds,
            transcript=transcript,
            outcome=outcome,
            failure_reason=reason,
        )
        db.add(call)
        db.flush()

        if reservation:
            room, guest, check_in, check_out = reservation
            start_at, end_at = stay_bounds(check_in, check_out)
            db.add(
                Booking(
                    resource_id=room.id,
                    guest_name=guest,
                    guest_phone=call.caller_number,
                    start_at=start_at,
                    end_at=end_at,
                    assistant_id=assistant.id,
                    status="pending" if index == 0 else "confirmed",
                    call_id=call.id,
                )
            )
            db.flush()
        added = True

    if added:
        db.commit()


@router.get("", response_model=list[CallOut])
def list_calls(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    _ensure_demo_data(db, current_user)
    _ensure_demo_calls(db, current_user)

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
