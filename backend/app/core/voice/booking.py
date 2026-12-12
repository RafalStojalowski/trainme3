"""Operacje na bazie wykonywane w trakcie rozmowy telefonicznej.

Zwykłe synchroniczne funkcje - worker głosowy woła je w osobnym wątku.
"""

import datetime
import json
import math
import re
from dataclasses import dataclass

from sqlalchemy import DateTime, Integer, String, insert, literal, select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from app.core.business import load_profile
from app.core.modules import load_workspace, resource_mode_condition
from app.core.room_state import blocks_stay, room_blocked_for_stay, rooms_needing_cleaning
from app.core.slots import (
    MAX_DAYS_AHEAD,
    MAX_PROPOSALS,
    SlotError,
    free_slots_for_day,
    insert_slot_booking,
    resolve_slot_request,
    visible_locations,
)
from app.core.venue_types import ACCOMMODATION, VENUE_TYPES_BY_KEY, stay_bounds
from app.models import Assistant, Booking, Call, CallReport, ClientUsage, Location, Resource


class BookingError(Exception):
    """Komunikat po polsku, który asystent może przekazać rozmówcy."""

def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

def load_assistant(
    db: DbSession, *, phone_number: str | None = None, assistant_id: int | None = None
) -> Assistant | None:
    query = select(Assistant).options(selectinload(Assistant.locations).selectinload(Location.resources))
    if assistant_id is not None:
        query = query.where(Assistant.id == assistant_id)
    elif phone_number:
        query = query.where(Assistant.phone_number == phone_number)
    else:
        return None
    return db.scalar(query)

def rejection(db: DbSession, assistant: Assistant) -> tuple[str, str] | None:
    """Zwraca (kod powodu, komunikat dla dzwoniącego), jeśli asystent nie może teraz przyjąć rozmowy."""
    if assistant.status == "offline":
        return "assistant_offline", "Przepraszamy, asystent jest w tej chwili niedostępny. Prosimy spróbować później."

    usage = db.scalar(select(ClientUsage).where(ClientUsage.user_id == assistant.user_id))
    if usage and usage.minutes_used >= usage.minutes_included:
        return "limit_exceeded", "Przepraszamy, asystent jest w tej chwili niedostępny. Prosimy o kontakt z obiektem."

    return None


def record_rejected_call(
    db: DbSession, assistant: Assistant, room_name: str, caller_number: str | None, reason: str
) -> None:
    """Odrzucone połączenie też trafia do statystyk - jako nieudane, z powodem."""
    now = _now()
    db.add(
        Call(
            user_id=assistant.user_id,
            assistant_id=assistant.id,
            room_name=room_name,
            caller_number=caller_number,
            status="rejected",
            started_at=now,
            ended_at=now,
            duration_seconds=0,
            outcome="failed",
            failure_reason=reason,
        )
    )
    db.commit()


@dataclass
class CallFacts:
    """Co wydarzyło się w rozmowie - zbierane przez narzędzia asystenta, służy do ustalenia wyniku."""

    searched: bool = False
    empty_search: bool = False
    booked: bool = False
    handoff: bool = False
    booking_error: str | None = None


def decide_outcome(facts: CallFacts, user_turns: int) -> tuple[str, str | None]:
    """Wynik rozmowy i - dla nieudanych - powód."""
    if facts.handoff:
        return "handoff", None
    if facts.booked:
        return "booked", None
    if user_turns == 0:
        return "failed", "no_speech"
    if facts.booking_error:
        return "failed", "booking_error"
    if facts.searched:
        return "failed", ("no_availability" if facts.empty_search else "not_completed")
    return "info", None

def start_call(db: DbSession, assistant: Assistant, room_name: str, caller_number: str | None) -> int:
    call = Call(
        user_id=assistant.user_id,
        assistant_id=assistant.id,
        room_name=room_name,
        caller_number=caller_number,
        status="in_progress",
        started_at=_now(),
    )
    db.add(call)
    db.commit()
    return call.id

def update_live_transcript(db: DbSession, call_id: int, transcript: list[dict]) -> None:
    """Bieżąca transkrypcja trwającej rozmowy - do podglądu na żywo w panelu."""
    call = db.get(Call, call_id)
    if not call or call.status != "in_progress":
        return
    call.transcript = json.dumps(transcript, ensure_ascii=False)
    db.commit()

def finish_call(
    db: DbSession,
    call_id: int,
    transcript: list[dict],
    recording_file: str | None = None,
    outcome: str | None = None,
    failure_reason: str | None = None,
) -> None:
    call = db.get(Call, call_id)
    if not call or call.status != "in_progress":
        return

    call.ended_at = _now()
    call.duration_seconds = int((call.ended_at - call.started_at).total_seconds())
    call.status = "completed"
    call.transcript = json.dumps(transcript, ensure_ascii=False)
    call.recording_file = recording_file
    call.outcome = outcome
    call.failure_reason = failure_reason
    # Zlecenie podsumowania dla API (app/core/call_reports.py). Gdy rozmówca milczał, nie ma czego podsumować.
    if any(turn["role"] == "user" for turn in transcript):
        db.add(CallReport(call_id=call.id, status="pending"))

    # Rozliczenie jak u operatora: każda rozpoczęta minuta.
    minutes = max(1, math.ceil(call.duration_seconds / 60))
    assistant = db.get(Assistant, call.assistant_id) if call.assistant_id else None
    if assistant:
        assistant.minutes_used += minutes
    usage = db.scalar(select(ClientUsage).where(ClientUsage.user_id == call.user_id))
    if usage:
        usage.minutes_used += minutes
    db.commit()

def _validate_stay(check_in: datetime.date, check_out: datetime.date) -> None:
    if check_in < datetime.date.today():
        raise BookingError("Data przyjazdu nie może być w przeszłości.")
    if check_out <= check_in:
        raise BookingError("Data wyjazdu musi być późniejsza niż data przyjazdu.")

def _overlapping(room_id, check_in: datetime.date, check_out: datetime.date):
    return Booking.overlapping(room_id, *stay_bounds(check_in, check_out))

def find_available_rooms(
    db: DbSession,
    assistant_id: int,
    check_in: datetime.date,
    check_out: datetime.date,
    guests: int,
) -> list[dict]:
    _validate_stay(check_in, check_out)
    assistant = load_assistant(db, assistant_id=assistant_id)
    if not assistant:
        return []

    nights = (check_out - check_in).days
    workspace = load_workspace(db, assistant.user_id)
    location_names = {
        location.id: location.name for location in assistant.locations if location.venue_type == ACCOMMODATION
    }
    rooms = db.scalars(
        select(Resource)
        .where(
            Resource.location_id.in_(location_names),
            Resource.capacity >= guests,
            Resource.is_active.is_(True),
            # Pokoje albo „cały lokal” - zależnie od ustawienia lokali w konfiguratorze.
            resource_mode_condition(workspace),
            ~_overlapping(Resource.id, check_in, check_out).exists(),
        )
        .order_by(Resource.price)
    ).all()

    # Pokoje po wymeldowaniu, jeszcze nieposprzątane, nie przyjmą pobytu zaczynającego się dziś.
    if blocks_stay(check_in, check_out):
        dirty = rooms_needing_cleaning(db, [room.id for room in rooms])
        rooms = [room for room in rooms if room.id not in dirty]

    return [
        {
            "room_id": room.id,
            "obiekt": location_names[room.location_id],
            "pokoj": room.name,
            "liczba_miejsc": room.capacity,
            "cena_za_noc_pln": room.price,
            "cena_za_pobyt_pln": room.price * nights,
            "udogodnienia": room.description,
        }
        for room in rooms
    ]

def create_reservation(
    db: DbSession,
    assistant_id: int,
    room_id: int,
    guest_name: str,
    guest_phone: str | None,
    check_in: datetime.date,
    check_out: datetime.date,
    dry_run: bool = False,
    call_id: int | None = None,
) -> dict:
    """dry_run: wszystkie sprawdzenia jak przy zapisie, ale bez zapisu - do testów asystenta."""
    _validate_stay(check_in, check_out)
    guest_name = guest_name.strip()
    if not guest_name:
        raise BookingError("Do rezerwacji potrzebne jest imię i nazwisko gościa.")

    owner_id = db.scalar(select(Assistant.user_id).where(Assistant.id == assistant_id))
    workspace = load_workspace(db, owner_id)
    # Asystent może rezerwować tylko pokoje (albo cały lokal) w obiektach swojego właściciela.
    row = db.execute(
        select(Resource, Location.name)
        .join(Location, Resource.location_id == Location.id)
        .where(
            Resource.id == room_id,
            Resource.is_active.is_(True),
            resource_mode_condition(workspace),
            Location.venue_type == ACCOMMODATION,
            Location.user_id == owner_id,
        )
    ).first()
    if not row:
        raise BookingError("Nie znaleziono takiego pokoju w obsługiwanych obiektach.")
    room, location_name = row

    if room_blocked_for_stay(db, room_id, check_in, check_out):
        raise BookingError("Ten pokój czeka jeszcze na sprzątanie po poprzednim gościu - nie można go teraz zarezerwować.")

    # Moduł rezerwacji decyduje, czy rezerwacja z rozmowy czeka na potwierdzenie właściciela.
    initial_status = "pending" if workspace.require_confirmation else "confirmed"

    if dry_run:
        if db.scalar(_overlapping(room_id, check_in, check_out)):
            raise BookingError("Ten pokój jest już zajęty w wybranym terminie.")
    else:
        # Sprawdzenie dostępności i zapis w jednym poleceniu SQL - dwie równoległe rozmowy
        # nie zarezerwują tego samego pokoju na nakładające się terminy.
        start_at, end_at = stay_bounds(check_in, check_out)
        result = db.execute(
            insert(Booking).from_select(
                [
                    "resource_id",
                    "guest_name",
                    "guest_phone",
                    "start_at",
                    "end_at",
                    "assistant_id",
                    "status",
                    "call_id",
                ],
                select(
                    literal(room_id, Integer),
                    literal(guest_name, String),
                    literal(guest_phone, String),
                    literal(start_at, DateTime),
                    literal(end_at, DateTime),
                    literal(assistant_id, Integer),
                    # Termin jest blokowany od razu, także gdy rezerwacja czeka na potwierdzenie.
                    literal(initial_status, String),
                    literal(call_id, Integer),
                ).where(~_overlapping(room_id, check_in, check_out).exists()),
            )
        )
        if result.rowcount == 0:
            db.rollback()
            raise BookingError("Ten pokój jest już zajęty w wybranym terminie.")
        db.commit()

    nights = (check_out - check_in).days
    return {
        "status": (
            "przyjęto - rezerwacja czeka na potwierdzenie przez obiekt"
            if initial_status == "pending"
            else "potwierdzono - rezerwacja jest wiążąca"
        ),
        "obiekt": location_name,
        "pokoj": room.name,
        "gosc": guest_name,
        "przyjazd": check_in.isoformat(),
        "wyjazd": check_out.isoformat(),
        "cena_za_pobyt_pln": room.price * nights,
    }


# --- Rezerwacje na godziny (restauracje, punkty usługowe, gabinety) ---


def _hhmm(value: datetime.datetime) -> str:
    return value.strftime("%H:%M")


def _owner_and_venue(db: DbSession, assistant_id: int):
    owner_id = db.scalar(select(Assistant.user_id).where(Assistant.id == assistant_id))
    if owner_id is None:
        raise BookingError("Asystent nie jest już dostępny.")
    workspace = load_workspace(db, owner_id)
    return owner_id, workspace, VENUE_TYPES_BY_KEY[workspace.venue_type]


def find_free_times(
    db: DbSession,
    assistant_id: int,
    day: datetime.date,
    preferred: datetime.time | None,
    party_size: int | None,
    service_id: int | None,
    resource_id: int | None = None,
) -> list[dict]:
    """Najbliższe wolne terminy względem preferowanej godziny - we wszystkich lokalach właściciela."""
    owner_id, workspace, venue = _owner_and_venue(db, assistant_id)
    today = datetime.date.today()
    if day < today:
        raise BookingError("Ta data już minęła.")
    if day > today + datetime.timedelta(days=MAX_DAYS_AHEAD):
        raise BookingError("Rezerwacje przyjmujemy najwyżej na rok do przodu.")
    if venue.uses_party_size and not party_size:
        raise BookingError("Podaj liczbę osób.")
    if venue.uses_services and not service_id:
        raise BookingError("Podaj usługę - service_id z listy usług.")

    profile = load_profile(db, owner_id)
    locations = visible_locations(db, owner_id, workspace.venue_type)
    offering = None
    if venue.uses_services:
        matches = [(loc, o) for loc in locations for o in loc.offerings if o.id == service_id and o.is_active]
        if not matches:
            raise BookingError("Nie znaleziono takiej usługi.")
        location, offering = matches[0]
        locations = [location]

    found = []
    for location in locations:
        for start, end, resource in free_slots_for_day(
            db, profile, location, day, party_size if venue.uses_party_size else None, offering, resource_id
        ):
            found.append((start, end, resource, location))

    if preferred is not None:
        target = datetime.datetime.combine(day, preferred)
        found.sort(key=lambda slot: abs((slot[0] - target).total_seconds()))
    return [
        {
            "resource_id": resource.id,
            "lokal": location.name,
            "zasob": resource.name,
            "data": start.date().isoformat(),
            "godzina": _hhmm(start),
            "do": _hhmm(end),
            **({"usluga": offering.name, "cena_pln": offering.price} if offering else {}),
        }
        for start, end, resource, location in found[:MAX_PROPOSALS]
    ]


def create_slot_booking(
    db: DbSession,
    assistant_id: int,
    resource_id: int,
    start_at: datetime.datetime,
    guest_name: str,
    guest_phone: str | None,
    party_size: int | None,
    service_id: int | None,
    dry_run: bool = False,
    call_id: int | None = None,
) -> dict:
    """dry_run: wszystkie sprawdzenia jak przy zapisie, ale bez zapisu - do testów asystenta."""
    guest_name = guest_name.strip()
    if not guest_name:
        raise BookingError("Do rezerwacji potrzebne jest imię i nazwisko.")
    owner_id, workspace, venue = _owner_and_venue(db, assistant_id)
    try:
        request = resolve_slot_request(
            db,
            owner_id,
            workspace.venue_type,
            resource_id,
            start_at,
            party_size or None,
            service_id or None,
            uses_party_size=venue.uses_party_size,
            uses_services=venue.uses_services,
            enforce_hours=True,
        )
    except SlotError as error:
        raise BookingError(str(error)) from None

    initial_status = "pending" if workspace.require_confirmation else "confirmed"
    if dry_run:
        if db.scalar(Booking.overlapping(request.resource.id, request.start_at, request.end_at).limit(1)):
            raise BookingError("Ten termin jest już zajęty.")
    elif insert_slot_booking(db, request, guest_name, guest_phone, initial_status, assistant_id, call_id) is None:
        raise BookingError("Ten termin jest już zajęty.")

    return {
        "status": (
            "przyjęto - rezerwacja czeka na potwierdzenie przez lokal"
            if initial_status == "pending"
            else "potwierdzono - rezerwacja jest wiążąca"
        ),
        "lokal": request.location.name,
        "zasob": request.resource.name,
        "gosc": guest_name,
        "data": request.start_at.date().isoformat(),
        "godzina": _hhmm(request.start_at),
        "do": _hhmm(request.end_at),
        **({"osoby": request.party_size} if request.party_size else {}),
        **({"usluga": request.offering.name, "cena_pln": request.offering.price} if request.offering else {}),
    }


def parse_date(value: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(value.strip())
    except ValueError:
        raise BookingError(f"Niepoprawna data '{value}' - użyj formatu RRRR-MM-DD.") from None


def parse_time(value: str) -> datetime.time | None:
    """Godzina "GG:MM"; pusty tekst = brak preferencji."""
    if not value or not value.strip():
        return None
    try:
        return datetime.time.fromisoformat(value.strip()).replace(second=0, microsecond=0)
    except ValueError:
        raise BookingError(f"Niepoprawna godzina '{value}' - użyj formatu GG:MM.") from None


# --- Potwierdzenie imienia i nazwiska ---
# Rozpoznawanie mowy często przekręca nazwiska, więc rezerwację przyjmujemy dopiero wtedy, gdy asystent
# odczytał rozmówcy imię i nazwisko w którejś wcześniejszej wypowiedzi, a rozmówca na to odpowiedział.

NAME_NOT_CONFIRMED = (
    "Najpierw wypowiedz w zdaniu imię i nazwisko rozmówcy w mianowniku, bez literowania, i poczekaj, aż je potwierdzi. "
    "Dopiero potem wywołaj rezerwację z dokładnie tą wersją imienia i nazwiska."
)
# Odmiana w zdaniu („Jana Nowaka”) - dopuszczamy końcówkę dłuższą o najwyżej tyle liter.
_INFLECTION_SLACK = 3


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _spoken_forms(text: str) -> list[str]:
    """Słowa wypowiedzi oraz nazwiska przeliterowane („N, O, W, A, K” -> „nowak”)."""
    words = _words(text)
    forms = list(words)
    letters: list[str] = []
    for word in [*words, ""]:
        if len(word) == 1:
            letters.append(word)
            continue
        if len(letters) >= 2:
            forms.append("".join(letters))
        letters = []
    return forms


def _mentions(word: str, forms: list[str]) -> bool:
    return any(form == word or (form.startswith(word) and len(form) - len(word) <= _INFLECTION_SLACK) for form in forms)


def name_was_confirmed(history: list[tuple[str, str]], guest_name: str) -> bool:
    """True, gdy któraś wypowiedź asystenta zawiera całe imię i nazwisko, a po niej odezwał się rozmówca.

    history: [(rola, tekst), ...] do bieżącej wypowiedzi rozmówcy włącznie (bez odpowiedzi, która właśnie powstaje).
    """
    name_words = [word for word in _words(guest_name) if len(word) >= 2]
    if not name_words:
        return False
    for index, (role, text) in enumerate(history):
        if role != "assistant":
            continue
        answered = any(later_role == "user" for later_role, _ in history[index + 1 :])
        forms = _spoken_forms(text)
        if answered and all(_mentions(word, forms) for word in name_words):
            return True
    return False
