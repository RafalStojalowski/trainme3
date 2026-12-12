"""Testowanie asystenta bez telefonii: sam model językowy (Gemini) i głos (Fish Audio).

Rozpoznawanie mowy robi przeglądarka, więc nie ma tu LiveKit ani Soniox. Narzędzia działają
na prawdziwych danych, ale rezerwacje są tylko symulowane - nic nie trafia do bazy.
"""

import datetime
import time

import httpx
import msgpack
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from sqlalchemy.orm import Session as DbSession

from app.config import settings
from app.core.errors import ExternalServiceError, ServiceUnavailableError
from app.core.voice import booking
from app.core.voice.greeting import clean_reply
from app.core.voice.prompt import booking_enabled, booking_unit, build_instructions, call_intro_for, follow_up_for
from app.models import Assistant
from app.schemas import TestInfoOut

FISH_AUDIO_TTS_URL = "https://api.fish.audio/v1/tts"
MAX_TOOL_STEPS = 4
# Modele odrzucają historię rozpoczętą od wypowiedzi asystenta, a powitanie jest właśnie pierwsze.
CALL_ANSWERED_NOTE = "(Rozmówca właśnie zadzwonił.)"


def _parse_date(value: str) -> datetime.date:
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise booking.BookingError(f"Niepoprawna data '{value}' - użyj formatu RRRR-MM-DD.") from None


def _require_confirmed_name(history: list[tuple[str, str]], guest_name: str) -> None:
    if not booking.name_was_confirmed(history, guest_name):
        raise booking.BookingError(booking.NAME_NOT_CONFIRMED)


def test_info(db: DbSession, assistant: Assistant) -> TestInfoOut:
    """Powitanie i instrukcje, z którymi asystent zaczyna rozmowę testową."""
    intro = call_intro_for(db, assistant)
    return TestInfoOut(
        intro=intro,
        greeting=follow_up_for(intro),
        instructions=build_instructions(assistant),
    )


def run_chat(db: DbSession, assistant: Assistant, history: list[tuple[str, str]]) -> dict:
    """Zwraca {"reply", "llm_ms", "tool_calls", "ended"} dla historii rozmowy [(rola, tekst), ...]."""
    if not settings.google_api_key:
        raise ServiceUnavailableError("Brak GOOGLE_API_KEY w backend/.env.")

    tool_calls: list[dict] = []
    ended = False

    def record(name: str, args: dict, run) -> dict | list:
        # Błąd biznesowy wracamy modelowi jako wynik, żeby wyjaśnił go rozmówcy - jak w rozmowie na żywo.
        try:
            result = run()
        except booking.BookingError as error:
            result = {"blad": str(error)}
        tool_calls.append({"name": name, "args": args, "result": result})
        return result

    def check_availability(check_in: str, check_out: str, guests: int = 1) -> list[dict]:
        """Zwraca wolne pokoje w obsługiwanych obiektach w podanym terminie, od najtańszego.

        Args:
            check_in: Data przyjazdu w formacie RRRR-MM-DD.
            check_out: Data wyjazdu w formacie RRRR-MM-DD.
            guests: Liczba osób.
        """
        return record(
            "check_availability",
            {"check_in": check_in, "check_out": check_out, "guests": guests},
            lambda: booking.find_available_rooms(
                db, assistant.id, _parse_date(check_in), _parse_date(check_out), guests
            ),
        )

    def create_reservation(room_id: int, guest_name: str, check_in: str, check_out: str) -> dict:
        """Tworzy rezerwację pokoju. Wywołaj od razu, gdy rozmówca na końcu rozmowy zgodzi się na rezerwację.

        Args:
            room_id: Identyfikator pokoju z wyniku check_availability.
            guest_name: Imię i nazwisko gościa.
            check_in: Data przyjazdu w formacie RRRR-MM-DD.
            check_out: Data wyjazdu w formacie RRRR-MM-DD.
        """
        return record(
            "create_reservation",
            {"room_id": room_id, "guest_name": guest_name, "check_in": check_in, "check_out": check_out},
            lambda: _require_confirmed_name(history, guest_name)
            or booking.create_reservation(
                db,
                assistant.id,
                room_id=room_id,
                guest_name=guest_name,
                guest_phone=None,
                check_in=_parse_date(check_in),
                check_out=_parse_date(check_out),
                dry_run=True,
            ),
        )

    def request_human(reason: str = "") -> dict:
        """Przekierowuje rozmowę do człowieka. Użyj, gdy rozmówca prosi o kontakt z człowiekiem, właścicielem
        lub recepcją albo gdy nie możesz mu pomóc.

        Args:
            reason: Krótko, czego dotyczy sprawa.
        """
        return record(
            "request_human",
            {"reason": reason},
            lambda: {"status": "tryb testowy - w prawdziwej rozmowie nastąpiłoby przekierowanie do człowieka"},
        )

    def end_call() -> dict:
        """Kończy rozmowę. Wywołaj zawsze, gdy rozmówca się żegna lub nie potrzebuje już pomocy - w tej samej
        odpowiedzi co krótkie pożegnanie."""
        nonlocal ended
        ended = True
        return record("end_call", {}, lambda: {"status": "rozmowa zakonczona"})

    def find_free_times(
        date: str, time: str = "", party_size: int = 0, service_id: int = 0, resource_id: int = 0
    ) -> list[dict]:
        """Zwraca najbliższe wolne terminy w podanym dniu, posortowane od najbliższego preferowanej godziny.

        Args:
            date: Dzień w formacie RRRR-MM-DD.
            time: Preferowana godzina w formacie GG:MM (puste = dowolna).
            party_size: Liczba osób (restauracje; 0 gdy nie dotyczy).
            service_id: Identyfikator usługi z listy usług (punkty usługowe, gabinety; 0 gdy nie dotyczy).
            resource_id: Konkretny stolik, stanowisko lub lekarz, jeśli rozmówca o to prosi (0 = dowolny).
        """
        return record(
            "find_free_times",
            {"date": date, "time": time, "party_size": party_size, "service_id": service_id, "resource_id": resource_id},
            lambda: booking.find_free_times(
                db,
                assistant.id,
                booking.parse_date(date),
                booking.parse_time(time),
                party_size or None,
                service_id or None,
                resource_id or None,
            ),
        )

    def create_booking(
        resource_id: int, date: str, time: str, guest_name: str, party_size: int = 0, service_id: int = 0
    ) -> dict:
        """Tworzy rezerwację na godzinę. Wywołaj od razu, gdy rozmówca na końcu rozmowy zgodzi się na rezerwację.

        Args:
            resource_id: Identyfikator z wyniku find_free_times.
            date: Dzień w formacie RRRR-MM-DD.
            time: Godzina rozpoczęcia w formacie GG:MM.
            guest_name: Imię i nazwisko.
            party_size: Liczba osób (restauracje; 0 gdy nie dotyczy).
            service_id: Identyfikator usługi (punkty usługowe, gabinety; 0 gdy nie dotyczy).
        """

        def run():
            _require_confirmed_name(history, guest_name)
            start = booking.parse_time(time)
            if start is None:
                raise booking.BookingError("Podaj godzinę rozpoczęcia w formacie GG:MM.")
            return booking.create_slot_booking(
                db,
                assistant.id,
                resource_id=resource_id,
                start_at=datetime.datetime.combine(booking.parse_date(date), start),
                guest_name=guest_name,
                guest_phone=None,
                party_size=party_size or None,
                service_id=service_id or None,
                dry_run=True,
            )

        return record(
            "create_booking",
            {"resource_id": resource_id, "date": date, "time": time, "guest_name": guest_name,
             "party_size": party_size, "service_id": service_id},
            run,
        )

    # Narzędzia rezerwacyjne tylko przy włączonym module „Kalendarz i rezerwacje”.
    tools = [request_human, end_call]
    if booking_enabled(assistant):
        if booking_unit(assistant) == "night":
            tools = [check_availability, create_reservation, *tools]
        else:
            tools = [find_free_times, create_booking, *tools]

    reply, llm_ms = generate_reply(history, build_instructions(assistant), tools)
    reply = clean_reply(reply)
    return {
        "reply": reply,
        "llm_ms": llm_ms,
        "tool_calls": tool_calls,
        "ended": ended or is_goodbye(reply),
    }


# Pożegnanie bez pytania kończy rozmowę także wtedy, gdy model pominął narzędzie end_call.
GOODBYE_PHRASES = (
    "do widzenia",
    "do usłyszenia",
    "miłego dnia",
    "miłego wieczoru",
    "miłego weekendu",
    "dobrego dnia",
    "dziękuję za rozmowę",
    "dziękuję za telefon",
    "żegnam",
)


def is_goodbye(reply: str) -> bool:
    """Odpowiedź asystenta jest samym pożegnaniem - zawiera zwrot pożegnalny i nie zadaje pytania."""
    text = reply.strip().lower()
    return bool(text) and "?" not in text and any(phrase in text for phrase in GOODBYE_PHRASES)


def generate_reply(history: list[tuple[str, str]], instructions: str, tools: list) -> tuple[str, int]:
    """Jedna odpowiedź Gemini z automatycznym wywoływaniem narzędzi. Wspólne dla testu w systemie
    i w wersji pokazowej (app/core/demo_voice.py). Zwraca (tekst odpowiedzi, czas modelu w ms)."""
    if not settings.google_api_key:
        raise ServiceUnavailableError("Brak GOOGLE_API_KEY w backend/.env.")

    contents = [
        types.Content(role="user" if role == "user" else "model", parts=[types.Part(text=text)])
        for role, text in history
    ]
    if not contents or contents[0].role == "model":
        contents.insert(0, types.Content(role="user", parts=[types.Part(text=CALL_ANSWERED_NOTE)]))

    client = genai.Client(api_key=settings.google_api_key)
    started = time.perf_counter()
    try:
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=instructions,
                tools=tools,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    maximum_remote_calls=MAX_TOOL_STEPS
                ),
            ),
        )
    except genai_errors.APIError as error:
        raise ExternalServiceError(f"Gemini odrzucił zapytanie: {error.message or error.code}") from None
    return response.text or "", round((time.perf_counter() - started) * 1000)


def synthesize_speech(assistant: Assistant, text: str) -> bytes:
    """Zwraca MP3 z głosem asystenta (Wojciech - jedyny dostępny głos)."""
    return synthesize_voice(text, settings.assistant_voice_id)


def synthesize_voice(text: str, voice_id: str | None) -> bytes:
    """MP3 z Fish Audio dla podanego głosu (None = głos domyślny modelu)."""
    if not settings.fish_audio_api_key:
        raise ServiceUnavailableError("Brak FISH_AUDIO_API_KEY w backend/.env.")

    payload = {
        "text": text,
        "format": "mp3",
        "mp3_bitrate": 128,
        "normalize": True,
        "latency": "balanced",
        "reference_id": voice_id,
    }
    try:
        response = httpx.post(
            FISH_AUDIO_TTS_URL,
            content=msgpack.packb(payload, use_bin_type=True),
            headers={
                "Authorization": f"Bearer {settings.fish_audio_api_key}",
                "Content-Type": "application/msgpack",
                "model": settings.fish_audio_model,
            },
            timeout=30,
        )
    except httpx.HTTPError:
        raise ExternalServiceError("Nie udało się połączyć z Fish Audio.") from None

    if response.status_code == 401:
        raise ExternalServiceError("Fish Audio odrzucił klucz API (401).")
    if response.status_code == 402:
        raise ExternalServiceError(
            "Fish Audio: brak środków API (402). Środki API są osobne od kredytów platformy - "
            "doładuj je na https://fish.audio/app/developers."
        )
    if response.status_code >= 400:
        try:
            reason = response.json().get("message")
        except ValueError:
            reason = None
        raise ExternalServiceError(
            f"Fish Audio zwrócił błąd {response.status_code}" + (f": {reason}" if reason else ".")
        )
    return response.content
