"""Test rozmowy z asystentem w wersji pokazowej i historia tych rozmów.

Działa jak test w systemie (app/voice/testing.py): mowę rozpoznaje przeglądarka, odpowiada Gemini, głos generuje
Fish Audio. Asystent zna wyłącznie dane z tabel demo_* i przyjmuje prawdziwe rezerwacje całego lokalu do kalendarza
demo (od razu potwierdzone; w wersji pokazowej nie ma pokoi). Dostępność sprawdza na żywo przy każdym pytaniu
i ponownie przy zapisie - jednym poleceniem SQL, więc równoległa rezerwacja tego samego terminu nie przejdzie.
Gdy termin jest zajęty, narzędzie zwraca najbliższe wolne terminy o tej samej długości pobytu. Każda rozmowa
trafia do demo_calls.
"""

import datetime
import json

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import Date, Integer, String, func, insert, literal, select
from sqlalchemy.orm import Session as DbSession

from app.auth import get_current_demo_account
from app.config import settings
from app.database import get_db
from app.demo import count_bookings, overlapping_booking
from app.models import DemoAccount, DemoAssistant, DemoBooking, DemoCall, DemoLocation
from app.schemas import (
    DEMO_MAX_BOOKINGS,
    DEMO_MAX_CALLS,
    DEMO_MAX_NIGHTS,
    DemoCallOut,
    DemoCallStatsOut,
    DemoTestChatIn,
    DemoTestChatOut,
    DemoTestInfoOut,
    TestSpeechIn,
)
from app.voice.prompt import DEFAULT_CALL_INTRO_NO_RECORDING, DEFAULT_FOLLOW_UP, WEEKDAYS
from app.voice.booking import NAME_NOT_CONFIRMED, name_was_confirmed
from app.voice.testing import TestServiceError, generate_reply, is_goodbye, synthesize_voice

router = APIRouter(prefix="/api/demo", tags=["demo-voice"])

HISTORY_LIMIT = 100
# Inne terminy przy braku miejsc: przesunięcie przyjazdu o najwyżej tyle dni w obie strony, najwyżej tyle propozycji.
ALTERNATIVE_SHIFT_DAYS = 7
MAX_ALTERNATIVES = 3


class DemoBookingError(Exception):
    """Komunikat po polsku, który asystent przekazuje rozmówcy."""


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


def _utc(value: datetime.datetime) -> datetime.datetime:
    return value.replace(tzinfo=datetime.timezone.utc)


def _assistant(db: DbSession, account: DemoAccount) -> DemoAssistant:
    assistant = db.scalar(select(DemoAssistant).where(DemoAssistant.account_id == account.id))
    if not assistant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assistant not found")
    return assistant


def _location(db: DbSession, account: DemoAccount) -> DemoLocation | None:
    return db.scalar(select(DemoLocation).where(DemoLocation.account_id == account.id))


def opening_line(assistant: DemoAssistant) -> str:
    # Wersja pokazowa nie nagrywa rozmów - stały wstęp bez zapowiedzi nagrania (jak w panelu asystenta demo).
    return f"{DEFAULT_CALL_INTRO_NO_RECORDING} {assistant.greeting.strip() or DEFAULT_FOLLOW_UP}"


def build_demo_instructions(assistant: DemoAssistant, location: DemoLocation | None) -> str:
    today = datetime.date.today()
    if location:
        place = (
            f"- {location.name}, {location.address}. {location.description}\n"
            f"  Rezerwuje się cały lokal: mieści do {location.capacity} os., {round(location.price, 2):g} zł za noc."
        )
    else:
        place = "Brak lokalu - nie możesz przyjmować rezerwacji."

    return f"""Jesteś wirtualnym asystentem (nazwa w systemie: „{assistant.name}”), który przez telefon obsługuje gości lokalu: odpowiada na pytania i przyjmuje rezerwacje.

Dzisiaj jest {WEEKDAYS[today.weekday()]}, {today.isoformat()}.

# Twój styl
{assistant.traits or "Uprzejmy, konkretny i pomocny."}

# Obsługiwany lokal
{place}

# Zasady rozmowy
- To rozmowa telefoniczna: mów krótko, naturalnie, jedno lub dwa zdania naraz. Zadawaj jedno pytanie na raz.
- Twoje odpowiedzi są czytane na głos. Nie używaj list, znaków specjalnych ani emoji. Daty, ceny i liczby zapisuj tak, jak się je wymawia.
- Odpowiadaj w języku rozmówcy, domyślnie po polsku.
- Opieraj się wyłącznie na informacjach powyżej i na wynikach narzędzi. Jeśli czegoś nie wiesz, powiedz to i zaproponuj kontakt z lokalem.
- Rozmowę otworzyłeś już powitaniem - to pierwsza wypowiedź asystenta w historii. Nie witaj się ponownie i nie przedstawiaj się drugi raz: od razu odpowiadaj na sprawę rozmówcy.

# Rezerwacje
- Rezerwuje się cały lokal - nie ma w nim osobnych pokoi do wyboru.
- Zanim powiesz, że termin jest wolny, sprawdź to narzędziem check_availability.
- Jeśli lokal jest w tym terminie zajęty, zaproponuj rozmówcy terminy z pola propozycje_innych_terminow. Nie wymyślaj innych terminów.
- Do rezerwacji potrzebujesz: daty przyjazdu i wyjazdu, liczby osób oraz imienia i nazwiska gościa.
- Imię i nazwisko: rozpoznawanie mowy często je przekręca. Gdy je usłyszysz, powtórz rozmówcy imię i nazwisko w mianowniku, dokładnie tak, jak trafią do rezerwacji, przeliteruj nazwisko (np. „Jan Nowak, nazwisko: N, O, W, A, K”) i zapytaj, czy pisownia się zgadza. Jeśli rozmówca poprawia, poproś o przeliterowanie i potwierdź jeszcze raz.
- Przed wywołaniem create_reservation powtórz wszystkie szczegóły wraz z ceną i poczekaj na wyraźne potwierdzenie. Imię i nazwisko podaj w narzędziu dokładnie w potwierdzonej wersji.
- Po udanym create_reservation powiedz, że rezerwacja jest potwierdzona.
- Jeśli create_reservation zwróci błąd (np. termin został właśnie zajęty), przeproś, sprawdź dostępność ponownie i zaproponuj inny termin.

# Zakończenie i przekierowanie
- Jeśli rozmówca prosi o kontakt z człowiekiem lub gdy nie potrafisz mu pomóc, użyj narzędzia request_human.
- Gdy rozmówca się żegna albo mówi, że to wszystko, odpowiedz jednym krótkim zdaniem pożegnania i w tej samej odpowiedzi wywołaj end_call. Nie zadawaj już wtedy żadnych pytań.
"""


# --- Narzędzia asystenta na danych demo (prawdziwe rezerwacje lokalu w kalendarzu demo) ---


def _parse_date(value: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(value.strip())
    except ValueError:
        raise DemoBookingError(f"Niepoprawna data '{value}' - użyj formatu RRRR-MM-DD.") from None


def _validate_stay(check_in: datetime.date, check_out: datetime.date) -> None:
    if check_in < datetime.date.today():
        raise DemoBookingError("Data przyjazdu nie może być w przeszłości.")
    if check_out <= check_in:
        raise DemoBookingError("Data wyjazdu musi być późniejsza niż data przyjazdu.")
    if (check_out - check_in).days > DEMO_MAX_NIGHTS:
        raise DemoBookingError(f"Pobyt może trwać najwyżej {DEMO_MAX_NIGHTS} nocy.")


def _is_free(db: DbSession, location: DemoLocation, check_in: datetime.date, check_out: datetime.date) -> bool:
    """Czytane na żywo z kalendarza demo."""
    return db.scalar(overlapping_booking(location.id, check_in, check_out).limit(1)) is None


def _alternatives(db: DbSession, location: DemoLocation, check_in, check_out) -> list[dict]:
    """Najbliższe wolne terminy o tej samej długości pobytu: przesunięcia +1, -1, +2, -2... dni."""
    length = check_out - check_in
    today = datetime.date.today()
    found = []
    for shift in range(1, ALTERNATIVE_SHIFT_DAYS + 1):
        for direction in (1, -1):
            start = check_in + datetime.timedelta(days=shift * direction)
            if start < today or not _is_free(db, location, start, start + length):
                continue
            found.append(
                {
                    "przyjazd": start.isoformat(),
                    "wyjazd": (start + length).isoformat(),
                    "cena_za_pobyt_pln": location.price * length.days,
                }
            )
            if len(found) >= MAX_ALTERNATIVES:
                return found
    return found


def _check_availability(db: DbSession, location: DemoLocation | None, check_in, check_out, guests: int) -> dict:
    _validate_stay(check_in, check_out)
    if location is None:
        raise DemoBookingError("Brak lokalu do rezerwacji.")
    if guests > location.capacity:
        # Za duża grupa nie zmieści się w żadnym terminie - inne daty nic nie pomogą.
        return {"wolny": False, "powod": f"Lokal mieści najwyżej {location.capacity} os.", "maks_liczba_osob": location.capacity}
    nights = (check_out - check_in).days
    if _is_free(db, location, check_in, check_out):
        return {
            "wolny": True,
            "lokal": location.name,
            "maks_liczba_osob": location.capacity,
            "cena_za_noc_pln": location.price,
            "cena_za_pobyt_pln": location.price * nights,
        }
    return {
        "wolny": False,
        "powod": "Lokal jest w tym terminie zajęty.",
        "propozycje_innych_terminow": _alternatives(db, location, check_in, check_out),
    }


def _create_reservation(
    db: DbSession,
    location: DemoLocation | None,
    guest_name: str,
    check_in,
    check_out,
    guests: int,
    call_id: int,
) -> dict:
    """Prawdziwa rezerwacja całego lokalu w kalendarzu demo, od razu potwierdzona."""
    _validate_stay(check_in, check_out)
    guest_name = guest_name.strip()
    if not guest_name:
        raise DemoBookingError("Do rezerwacji potrzebne jest imię i nazwisko gościa.")
    if location is None:
        raise DemoBookingError("Brak lokalu do rezerwacji.")
    if guests > location.capacity:
        raise DemoBookingError(f"Lokal mieści najwyżej {location.capacity} os.")
    if count_bookings(db, location.id) >= DEMO_MAX_BOOKINGS:
        raise DemoBookingError("Kalendarz wersji pokazowej jest pełny - nie można dodać kolejnej rezerwacji.")

    # Ponowne sprawdzenie i zapis jednym poleceniem: rezerwacja powstaje tylko, jeśli lokal nadal jest wolny.
    result = db.execute(
        insert(DemoBooking).from_select(
            ["location_id", "guest_name", "check_in", "check_out", "call_id"],
            select(
                literal(location.id, Integer),
                literal(guest_name, String),
                literal(check_in, Date),
                literal(check_out, Date),
                literal(call_id, Integer),
            ).where(~overlapping_booking(location.id, check_in, check_out).exists()),
        )
    )
    if result.rowcount == 0:
        db.rollback()
        raise DemoBookingError("Ten termin został właśnie zajęty.")
    db.commit()
    return {
        "status": "potwierdzono - rezerwacja jest w kalendarzu",
        "lokal": location.name,
        "gosc": guest_name,
        "liczba_osob": guests,
        "przyjazd": check_in.isoformat(),
        "wyjazd": check_out.isoformat(),
        "cena_za_pobyt_pln": location.price * (check_out - check_in).days,
    }


def _confirmed_name_or_error(history: list[tuple[str, str]], guest_name: str) -> None:
    """Rezerwacja tylko po odczytaniu rozmówcy imienia i nazwiska i jego odpowiedzi (patrz name_was_confirmed)."""
    if not name_was_confirmed(history, guest_name):
        raise DemoBookingError(NAME_NOT_CONFIRMED)


def run_demo_chat(db: DbSession, account: DemoAccount, history: list[tuple[str, str]], call_id: int) -> dict:
    assistant = _assistant(db, account)
    location = _location(db, account)
    tool_calls: list[dict] = []
    state = {"ended": False}

    def record(name: str, args: dict, run):
        try:
            result = run()
        except DemoBookingError as error:
            result = {"blad": str(error)}
        tool_calls.append({"name": name, "args": args, "result": result})
        return result

    def check_availability(check_in: str, check_out: str, guests: int = 1) -> dict:
        """Sprawdza, czy lokal jest wolny w podanym terminie dla podanej liczby osób, i podaje cenę pobytu.
        Gdy termin jest zajęty, zwraca najbliższe wolne terminy o tej samej długości (propozycje_innych_terminow).

        Args:
            check_in: Data przyjazdu w formacie RRRR-MM-DD.
            check_out: Data wyjazdu w formacie RRRR-MM-DD.
            guests: Liczba osób.
        """
        return record(
            "check_availability",
            {"check_in": check_in, "check_out": check_out, "guests": guests},
            lambda: _check_availability(db, location, _parse_date(check_in), _parse_date(check_out), guests),
        )

    def create_reservation(guest_name: str, check_in: str, check_out: str, guests: int = 1) -> dict:
        """Rezerwuje cały lokal. Wywołaj dopiero po wyraźnym potwierdzeniu szczegółów przez rozmówcę.

        Args:
            guest_name: Imię i nazwisko gościa.
            check_in: Data przyjazdu w formacie RRRR-MM-DD.
            check_out: Data wyjazdu w formacie RRRR-MM-DD.
            guests: Liczba osób.
        """
        return record(
            "create_reservation",
            {"guest_name": guest_name, "check_in": check_in, "check_out": check_out, "guests": guests},
            lambda: _confirmed_name_or_error(history, guest_name)
            or _create_reservation(db, location, guest_name, _parse_date(check_in), _parse_date(check_out), guests, call_id),
        )

    def request_human(reason: str = "") -> dict:
        """Przekierowuje rozmowę do człowieka. Użyj, gdy rozmówca prosi o kontakt z człowiekiem albo gdy nie
        możesz mu pomóc.

        Args:
            reason: Krótko, czego dotyczy sprawa.
        """
        return record(
            "request_human",
            {"reason": reason},
            lambda: {"status": "wersja pokazowa - w prawdziwej rozmowie nastąpiłoby przekierowanie do człowieka"},
        )

    def end_call() -> dict:
        """Kończy rozmowę. Wywołaj zawsze, gdy rozmówca się żegna lub nie potrzebuje już pomocy - w tej samej
        odpowiedzi co krótkie pożegnanie."""
        state["ended"] = True
        return record("end_call", {}, lambda: {"status": "rozmowa zakonczona"})

    reply, llm_ms = generate_reply(
        history,
        build_demo_instructions(assistant, location),
        [check_availability, create_reservation, request_human, end_call],
    )
    # Pożegnanie bez pytania kończy rozmowę także wtedy, gdy model pominął narzędzie end_call.
    return {"reply": reply, "llm_ms": llm_ms, "tool_calls": tool_calls, "ended": state["ended"] or is_goodbye(reply)}


# --- Zapis rozmów ---


def _outcome(previous: str, tool_calls: list[dict]) -> str:
    """Wynik rozmowy liczony narastająco: przekierowanie > rezerwacja > informacja."""
    names = {call["name"] for call in tool_calls if not (isinstance(call["result"], dict) and "blad" in call["result"])}
    if previous == "handoff" or "request_human" in names:
        return "handoff"
    if previous == "booked" or "create_reservation" in names:
        return "booked"
    return "info"


def _owned_call(db: DbSession, account: DemoAccount, call_id: int) -> DemoCall:
    call = db.scalar(select(DemoCall).where(DemoCall.id == call_id, DemoCall.account_id == account.id))
    if not call:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    return call


def _call_out(call: DemoCall) -> DemoCallOut:
    transcript = json.loads(call.transcript)
    return DemoCallOut(
        id=call.id,
        started_at=_utc(call.started_at),
        ended_at=_utc(call.ended_at),
        duration_seconds=max(0, int((call.ended_at - call.started_at).total_seconds())),
        outcome=call.outcome,
        user_turns=sum(1 for turn in transcript if turn["role"] == "user"),
        transcript=transcript,
    )


def _service(run):
    try:
        return run()
    except TestServiceError as error:
        # Komunikaty TestServiceError są nasze (brak klucza, błąd usługi) - bez treści odpowiedzi zewnętrznych usług.
        detail = "Usługa rozmowy jest chwilowo niedostępna." if error.status_code >= 500 else str(error)
        raise HTTPException(status_code=error.status_code, detail=detail) from None


def _calls_count(db: DbSession, account: DemoAccount) -> int:
    return db.scalar(select(func.count(DemoCall.id)).where(DemoCall.account_id == account.id)) or 0


@router.get("/test/info", response_model=DemoTestInfoOut)
def test_info(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    """Powitanie, od którego zaczyna się rozmowa testowa. Samo otwarcie rozmowy niczego nie zapisuje."""
    return DemoTestInfoOut(
        greeting=opening_line(_assistant(db, account)),
        remaining_calls=max(0, DEMO_MAX_CALLS - _calls_count(db, account)),
    )


@router.post("/test/chat", response_model=DemoTestChatOut)
def test_chat(
    payload: DemoTestChatIn,
    account: DemoAccount = Depends(get_current_demo_account),
    db: DbSession = Depends(get_db),
):
    if payload.call_id is None:
        # Pierwsza wypowiedź rozmówcy zakłada rozmowę - dopiero ona liczy się do limitu.
        if _calls_count(db, account) >= DEMO_MAX_CALLS:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Demo call limit reached")
        now = _now()
        call = DemoCall(account_id=account.id, started_at=now, ended_at=now)
        db.add(call)
        db.flush()
    else:
        call = _owned_call(db, account, payload.call_id)
        if call.ended:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Call already ended")

    history = [(message.role, message.text) for message in payload.messages]
    # Rozmowa musi istnieć w bazie przed wywołaniem narzędzi - rezerwacja zapamiętuje, z której rozmowy pochodzi.
    db.commit()
    call_id = call.id
    result = _service(lambda: run_demo_chat(db, account, history, call_id))
    call = _owned_call(db, account, call_id)

    transcript = [{"role": role, "text": text} for role, text in history]
    if result["reply"].strip():
        transcript.append({"role": "assistant", "text": result["reply"].strip()})
    call.transcript = json.dumps(transcript, ensure_ascii=False)
    call.ended_at = _now()
    call.outcome = _outcome(call.outcome, result["tool_calls"])
    call.ended = result["ended"]
    db.commit()
    return DemoTestChatOut(call_id=call.id, **result)


@router.post("/test/speech")
def test_speech(payload: TestSpeechIn, account: DemoAccount = Depends(get_current_demo_account)):
    # Głos „Wojciech” (jedyny w wersji pokazowej); bez skonfigurowanego identyfikatora - głos domyślny.
    audio = _service(lambda: synthesize_voice(payload.text, settings.assistant_voice_id))
    return Response(content=audio, media_type="audio/mpeg")


@router.get("/calls", response_model=list[DemoCallOut])
def list_calls(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    calls = db.scalars(
        select(DemoCall)
        .where(DemoCall.account_id == account.id)
        .order_by(DemoCall.started_at.desc())
        .limit(HISTORY_LIMIT)
    )
    # Rozmowa bez żadnej wypowiedzi rozmówcy (samo powitanie) nie jest rozmową - pomijamy ją w historii.
    return [out for out in (_call_out(call) for call in calls) if out.user_turns > 0]


@router.get("/calls/stats", response_model=DemoCallStatsOut)
def call_stats(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    calls = [
        out
        for out in (_call_out(call) for call in db.scalars(select(DemoCall).where(DemoCall.account_id == account.id)))
        if out.user_turns > 0
    ]
    week_ago = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=7)
    started_total = _calls_count(db, account)
    return DemoCallStatsOut(
        total=len(calls),
        last_7_days=sum(1 for call in calls if call.started_at >= week_ago),
        booked=sum(1 for call in calls if call.outcome == "booked"),
        handoff=sum(1 for call in calls if call.outcome == "handoff"),
        info=sum(1 for call in calls if call.outcome == "info"),
        average_duration_seconds=round(sum(call.duration_seconds for call in calls) / len(calls)) if calls else 0,
        last_call_at=max((call.started_at for call in calls), default=None),
        remaining=max(0, DEMO_MAX_CALLS - started_total),
    )
