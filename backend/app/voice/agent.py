"""Worker głosowy: odbiera połączenia z LiveKit i prowadzi rozmowę.

Uruchamianie (osobny proces obok API):

    uv run python -m app.voice.agent dev
"""

import asyncio
import datetime
import json
import logging
from dataclasses import dataclass

from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    JobContext,
    JobProcess,
    RunContext,
    ToolError,
    cli,
    function_tool,
)
from livekit.agents.beta.tools import EndCallTool
from livekit.agents.types import FlushSentinel
from livekit.agents.voice.recorder_io import RecorderIO
from livekit.plugins import fishaudio, google, silero, soniox

from app.config import settings
from app.database import SessionLocal
from app.models import User
from app.core.voice import booking
from app.core.modules import load_workspace
from app.core.voice.greeting import GreetingFilter
from app.core.voice.prompt import booking_enabled, booking_unit, build_instructions, call_intro_for, follow_up_for
from app.core.voice.recordings import RECORDINGS_DIR

logger = logging.getLogger("trainme.voice")

UNKNOWN_NUMBER_MESSAGE = "Przepraszamy, ten numer nie jest obecnie obsługiwany."

# Rozmówca może przerwać asystentowi w każdej chwili poza wstępem
# (informacja o asystencie i nagrywaniu, patrz _say_opening). W historii rozmowy zostaje wtedy tylko to,
# co zdążył usłyszeć, a narzędzie, które już pracuje (np. zapis rezerwacji), kończy się normalnie.
TURN_HANDLING = {
    "interruption": {
        "enabled": True,
        # Wykrywanie lokalne (Silero). "adaptive" wysyłałoby dźwięk rozmowy do chmury LiveKit.
        "mode": "vad",
        # Tyle sekund mowy rozmówcy wycisza asystenta.
        "min_duration": 0.35,
        # Kaszel albo hałas bez słów: asystent po chwili mówi dalej od miejsca, w którym ucichł.
        "resume_false_interruption": True,
        "false_interruption_timeout": 1.5,
    }
}


@dataclass
class CallSetup:
    assistant_id: int
    instructions: str
    # Wstęp z informacją o asystencie i nagrywaniu (nie do przerwania), potem pytanie, w czym pomóc
    # (puste, gdy wstęp sam kończy się pytaniem).
    intro: str
    greeting: str
    voice_id: str | None
    # Ustawione, gdy asystent nie może przyjąć rozmowy - wtedy call_id jest puste.
    rejection: str | None
    call_id: int | None
    handoff_number: str | None = None
    # Moduł „Kalendarz i rezerwacje” - bez niego asystent nie dostaje narzędzi rezerwacyjnych.
    booking_enabled: bool = False
    # "night" (noclegi) albo "slot" (rezerwacje na godziny) - decyduje o zestawie narzędzi.
    booking_unit: str = "night"
    # Nagrywanie rozmowy (moduł asystenta; w gabinetach domyślnie wyłączone).
    record_calls: bool = True


def _prepare_call(
    room_name: str, called_number: str | None, caller_number: str | None, assistant_id: int | None
) -> CallSetup | None:
    with SessionLocal() as db:
        assistant = booking.load_assistant(db, phone_number=called_number, assistant_id=assistant_id)
        if not assistant:
            return None

        rejected = booking.rejection(db, assistant)
        owner = db.get(User, assistant.user_id)
        intro = call_intro_for(db, assistant)
        setup = CallSetup(
            assistant_id=assistant.id,
            instructions=build_instructions(assistant),
            intro=intro,
            greeting=follow_up_for(intro),
            voice_id=settings.assistant_voice_id,
            rejection=rejected[1] if rejected else None,
            call_id=None,
            handoff_number=owner.handoff_number if owner else None,
            booking_enabled=booking_enabled(assistant),
            booking_unit=booking_unit(assistant),
            record_calls=load_workspace(db, assistant.user_id).record_calls,
        )
        if rejected:
            booking.record_rejected_call(db, assistant, room_name, caller_number, rejected[0])
        else:
            setup.call_id = booking.start_call(db, assistant, room_name, caller_number)
        return setup


def _finish_call(
    call_id: int,
    transcript: list[dict],
    recording_file: str | None,
    outcome: str,
    failure_reason: str | None,
) -> None:
    with SessionLocal() as db:
        booking.finish_call(db, call_id, transcript, recording_file, outcome, failure_reason)


def _save_live_transcript(call_id: int, transcript: list[dict]) -> None:
    with SessionLocal() as db:
        booking.update_live_transcript(db, call_id, transcript)


def _find_available_rooms(assistant_id: int, check_in: datetime.date, check_out: datetime.date, guests: int):
    with SessionLocal() as db:
        return booking.find_available_rooms(db, assistant_id, check_in, check_out, guests)


def _create_reservation(assistant_id: int, **kwargs) -> dict:
    with SessionLocal() as db:
        return booking.create_reservation(db, assistant_id, **kwargs)


def _find_free_times(assistant_id: int, **kwargs) -> list[dict]:
    with SessionLocal() as db:
        return booking.find_free_times(db, assistant_id, **kwargs)


def _create_slot_booking(assistant_id: int, **kwargs) -> dict:
    with SessionLocal() as db:
        return booking.create_slot_booking(db, assistant_id, **kwargs)


def _parse_date(value: str) -> datetime.date:
    try:
        return booking.parse_date(value)
    except booking.BookingError as error:
        raise ToolError(str(error)) from None


def _parse_time(value: str) -> datetime.time | None:
    try:
        return booking.parse_time(value)
    except booking.BookingError as error:
        raise ToolError(str(error)) from None


async def _transfer_to_number(room_name: str, participant_identity: str, number: str) -> None:
    """Przekazuje rozmowę SIP na podany numer (LiveKit SIP transfer)."""
    from livekit import api

    async with api.LiveKitAPI(
        url=settings.livekit_url, api_key=settings.livekit_api_key, api_secret=settings.livekit_api_secret
    ) as lkapi:
        await lkapi.sip.transfer_sip_participant(
            api.TransferSIPParticipantRequest(
                room_name=room_name,
                participant_identity=participant_identity,
                transfer_to=f"tel:{number}",
                play_dialtone=False,
            )
        )


class InterruptibleEndCallTool(EndCallTool):
    """Kończy rozmowę po pożegnaniu, chyba że rozmówca je przerwał - wtedy ma jeszcze coś do powiedzenia."""

    async def _end_call(self, ctx: RunContext) -> str | None:
        def on_speech_done(speech) -> None:
            if speech.interrupted:
                return
            ctx.session.once("close", self._on_session_close)
            ctx.session.shutdown()

        ctx.speech_handle.add_done_callback(on_speech_done)
        return self._end_instructions


class HotelAssistant(Agent):
    """Asystent informacyjny: odpowiada na pytania i przekierowuje do człowieka."""

    def __init__(
        self,
        setup: CallSetup,
        caller_number: str | None,
        room_name: str,
        participant_identity: str,
    ) -> None:
        super().__init__(
            instructions=setup.instructions,
            tools=[InterruptibleEndCallTool(end_instructions="Pożegnaj się krótko z rozmówcą.")],
        )
        self._assistant_id = setup.assistant_id
        self._call_id = setup.call_id
        self._caller_number = caller_number
        self._room_name = room_name
        self._participant_identity = participant_identity
        self._handoff_number = setup.handoff_number
        # Zapis przebiegu rozmowy - na jego podstawie ustalamy wynik (booking.decide_outcome).
        self.facts = booking.CallFacts()

    async def llm_node(self, chat_ctx, tools, model_settings):
        """Wycina ponowne powitanie z odpowiedzi modelu, zanim usłyszy je rozmówca (app/core/voice/greeting.py)."""
        greeting_filter = GreetingFilter()
        async for chunk in Agent.default.llm_node(self, chat_ctx, tools, model_settings):
            if isinstance(chunk, str):
                if text := greeting_filter.feed(chunk):
                    yield text
                continue
            if isinstance(chunk, FlushSentinel):
                if text := greeting_filter.finish():
                    yield text
            elif chunk.delta and chunk.delta.tool_calls:
                # Po samym powitaniu i tak nastąpi odpowiedź z wynikiem narzędzia - bez dodatkowego pytania.
                text = greeting_filter.feed(chunk.delta.content or "") + greeting_filter.finish(use_follow_up=False)
                chunk = chunk.model_copy(update={"delta": chunk.delta.model_copy(update={"content": text or None})})
            elif chunk.delta and chunk.delta.content:
                text = greeting_filter.feed(chunk.delta.content)
                chunk = chunk.model_copy(update={"delta": chunk.delta.model_copy(update={"content": text or None})})
            yield chunk
        if text := greeting_filter.finish():
            yield text

    def _require_confirmed_name(self, guest_name: str) -> None:
        """Rezerwacja tylko po odczytaniu rozmówcy imienia i nazwiska i jego odpowiedzi (booking.name_was_confirmed)."""
        try:
            history = [
                (message.role, message.text_content)
                for message in self.session.history.messages()
                if message.role in ("user", "assistant") and message.text_content
            ]
        except Exception:
            # Brak dostępu do historii nie może zablokować rezerwacji - zostaje wtedy sama zasada z instrukcji.
            logger.exception("brak historii rozmowy %s przy sprawdzaniu nazwiska", self._call_id)
            return
        if not booking.name_was_confirmed(history, guest_name):
            self.facts.booking_error = booking.NAME_NOT_CONFIRMED
            raise ToolError(booking.NAME_NOT_CONFIRMED)

    @function_tool
    async def request_human(self, reason: str = "") -> str:
        """Przekierowuje rozmowę do człowieka. Użyj, gdy rozmówca prosi o kontakt z człowiekiem, właścicielem
        lub recepcją albo gdy nie możesz mu pomóc.

        Args:
            reason: Krótko, czego dotyczy sprawa.
        """
        self.facts.handoff = True
        if not self._handoff_number:
            return (
                "Przekierowanie nie jest skonfigurowane. Powiedz rozmówcy, że nie możesz teraz połączyć go "
                "z człowiekiem i że najlepiej skontaktować się bezpośrednio z obiektem."
            )
        try:
            await _transfer_to_number(self._room_name, self._participant_identity, self._handoff_number)
        except Exception:
            logger.exception("nie udało się przekierować rozmowy %s", self._call_id)
            return "Nie udało się połączyć z człowiekiem. Przeproś rozmówcę i zaproponuj kontakt z obiektem."
        return "Rozmowa jest przekierowywana do człowieka. Powiedz jedno krótkie zdanie, że łączysz z pracownikiem."


class BookingAssistant(HotelAssistant):
    """Asystent z modułem rezerwacji: dodatkowo sprawdza dostępność i przyjmuje rezerwacje."""

    @function_tool
    async def check_availability(self, check_in: str, check_out: str, guests: int = 1) -> list[dict]:
        """Zwraca wolne pokoje w obsługiwanych obiektach w podanym terminie, od najtańszego.

        Args:
            check_in: Data przyjazdu w formacie RRRR-MM-DD.
            check_out: Data wyjazdu w formacie RRRR-MM-DD.
            guests: Liczba osób.
        """
        try:
            rooms = await asyncio.to_thread(
                _find_available_rooms, self._assistant_id, _parse_date(check_in), _parse_date(check_out), guests
            )
        except booking.BookingError as error:
            self.facts.booking_error = str(error)
            raise ToolError(str(error)) from None
        self.facts.searched = True
        self.facts.empty_search = not rooms
        return rooms

    @function_tool
    async def create_reservation(self, room_id: int, guest_name: str, check_in: str, check_out: str) -> dict:
        """Tworzy rezerwację pokoju. Wywołaj od razu, gdy rozmówca na końcu rozmowy zgodzi się na rezerwację.

        Args:
            room_id: Identyfikator pokoju z wyniku check_availability.
            guest_name: Imię i nazwisko gościa.
            check_in: Data przyjazdu w formacie RRRR-MM-DD.
            check_out: Data wyjazdu w formacie RRRR-MM-DD.
        """
        self._require_confirmed_name(guest_name)
        try:
            result = await asyncio.to_thread(
                _create_reservation,
                self._assistant_id,
                room_id=room_id,
                guest_name=guest_name,
                guest_phone=self._caller_number,
                check_in=_parse_date(check_in),
                check_out=_parse_date(check_out),
                call_id=self._call_id,
            )
        except booking.BookingError as error:
            self.facts.booking_error = str(error)
            raise ToolError(str(error)) from None
        self.facts.booked = True
        return result


class SlotBookingAssistant(HotelAssistant):
    """Asystent z rezerwacjami na godziny (restauracje, punkty usługowe, gabinety)."""

    @function_tool
    async def find_free_times(
        self, date: str, time: str = "", party_size: int = 0, service_id: int = 0, resource_id: int = 0
    ) -> list[dict]:
        """Zwraca najbliższe wolne terminy w podanym dniu, posortowane od najbliższego preferowanej godziny.

        Args:
            date: Dzień w formacie RRRR-MM-DD.
            time: Preferowana godzina w formacie GG:MM (puste = dowolna).
            party_size: Liczba osób (restauracje; 0 gdy nie dotyczy).
            service_id: Identyfikator usługi z listy usług (punkty usługowe, gabinety; 0 gdy nie dotyczy).
            resource_id: Konkretny stolik, stanowisko lub lekarz, jeśli rozmówca o to prosi (0 = dowolny).
        """
        try:
            slots = await asyncio.to_thread(
                _find_free_times,
                self._assistant_id,
                day=_parse_date(date),
                preferred=_parse_time(time),
                party_size=party_size or None,
                service_id=service_id or None,
                resource_id=resource_id or None,
            )
        except booking.BookingError as error:
            self.facts.booking_error = str(error)
            raise ToolError(str(error)) from None
        self.facts.searched = True
        self.facts.empty_search = not slots
        return slots

    @function_tool
    async def create_booking(
        self, resource_id: int, date: str, time: str, guest_name: str, party_size: int = 0, service_id: int = 0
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
        start = _parse_time(time)
        if start is None:
            raise ToolError("Podaj godzinę rozpoczęcia w formacie GG:MM.")
        self._require_confirmed_name(guest_name)
        try:
            result = await asyncio.to_thread(
                _create_slot_booking,
                self._assistant_id,
                resource_id=resource_id,
                start_at=datetime.datetime.combine(_parse_date(date), start),
                guest_name=guest_name,
                guest_phone=self._caller_number,
                party_size=party_size or None,
                service_id=service_id or None,
                call_id=self._call_id,
            )
        except booking.BookingError as error:
            self.facts.booking_error = str(error)
            raise ToolError(str(error)) from None
        self.facts.booked = True
        return result


def _build_tts(voice_id: str | None) -> fishaudio.TTS:
    options = {"api_key": settings.fish_audio_api_key, "model": settings.fish_audio_model}
    voice_id = voice_id or settings.fish_audio_default_voice_id
    if voice_id:
        options["voice_id"] = voice_id
    return fishaudio.TTS(**options)


async def _say_and_hang_up(ctx: JobContext, tts: fishaudio.TTS, text: str) -> None:
    session = AgentSession(tts=tts)
    await session.start(agent=Agent(instructions=""), room=ctx.room)
    await session.say(text, allow_interruptions=False)
    await ctx.delete_room()


async def _say_opening(session: AgentSession, setup: CallSetup) -> None:
    """Wstęp rozmówca musi usłyszeć w całości (to, co powie w jego trakcie, jest pomijane). Pytanie po nim może przerwać."""
    intro = session.say(setup.intro, allow_interruptions=False)
    await (session.say(setup.greeting) if setup.greeting else intro)


def _assistant_id_from_metadata(metadata: str) -> int | None:
    # Połączenia telefoniczne rozpoznajemy po numerze; metadane zadania pozwalają
    # uruchomić konkretnego asystenta bez telefonu (np. rozmowa próbna z przeglądarki).
    try:
        return int(json.loads(metadata)["assistant_id"])
    except (ValueError, KeyError, TypeError):
        return None


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


server = AgentServer(
    setup_fnc=prewarm,
    ws_url=settings.livekit_url,
    api_key=settings.livekit_api_key,
    api_secret=settings.livekit_api_secret,
)


@server.rtc_session(agent_name=settings.livekit_agent_name)
async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()
    participant = await ctx.wait_for_participant()
    called_number = participant.attributes.get("sip.trunkPhoneNumber")
    caller_number = participant.attributes.get("sip.phoneNumber")

    setup = await asyncio.to_thread(
        _prepare_call,
        ctx.room.name,
        called_number,
        caller_number,
        _assistant_id_from_metadata(ctx.job.metadata),
    )
    tts = _build_tts(setup.voice_id if setup else None)
    if setup is None or setup.rejection:
        await _say_and_hang_up(ctx, tts, setup.rejection if setup else UNKNOWN_NUMBER_MESSAGE)
        return

    session = AgentSession(
        stt=soniox.STT(
            api_key=settings.soniox_api_key,
            params=soniox.STTOptions(language_hints=["pl", "en"]),
        ),
        llm=google.LLM(model=settings.gemini_model, api_key=settings.google_api_key),
        tts=tts,
        vad=ctx.proc.userdata["vad"],
        turn_handling=TURN_HANDLING,
        # Domyślnie przez pierwsze 3 sekundy mowy asystenta nie da się mu przerwać (strojenie echa w przeglądarce).
        aec_warmup_duration=None,
    )

    if not setup.booking_enabled:
        agent_class = HotelAssistant
    else:
        agent_class = BookingAssistant if setup.booking_unit == "night" else SlotBookingAssistant
    agent = agent_class(setup, caller_number, ctx.room.name, participant.identity)
    recorder: RecorderIO | None = None
    recording_name = f"call_{setup.call_id}.ogg"

    def current_transcript() -> list[dict]:
        return [
            {"role": message.role, "text": message.text_content}
            for message in session.history.messages()
            if message.role in ("user", "assistant") and message.text_content
        ]

    # Podgląd na żywo w panelu: po każdej wypowiedzi zapisujemy bieżącą transkrypcję.
    # Zapisy idą po kolei (blokada), żeby starsza wersja nie nadpisała nowszej.
    live_lock = asyncio.Lock()
    live_tasks: set[asyncio.Task] = set()

    async def push_live_transcript() -> None:
        async with live_lock:
            try:
                await asyncio.to_thread(_save_live_transcript, setup.call_id, current_transcript())
            except Exception:
                logger.exception("nie udało się zapisać bieżącej transkrypcji rozmowy %s", setup.call_id)

    @session.on("conversation_item_added")
    def _on_conversation_item(_event) -> None:
        task = asyncio.create_task(push_live_transcript())
        live_tasks.add(task)
        task.add_done_callback(live_tasks.discard)

    async def save_call() -> None:
        async with live_lock:
            transcript = current_transcript()
        recording_file = None
        if recorder is not None:
            try:
                await recorder.aclose()
                if (RECORDINGS_DIR / recording_name).exists():
                    recording_file = recording_name
            except Exception:
                logger.exception("nie udało się zapisać nagrania rozmowy %s", setup.call_id)
        user_turns = sum(1 for turn in transcript if turn["role"] == "user")
        outcome, failure_reason = booking.decide_outcome(agent.facts, user_turns)
        await asyncio.to_thread(
            _finish_call, setup.call_id, transcript, recording_file, outcome, failure_reason
        )

    ctx.add_shutdown_callback(save_call)

    # record=False: nagrania nie wysyłamy do chmury LiveKit - zapisujemy je sami, lokalnie (niżej).
    await session.start(agent=agent, room=ctx.room, record=False)

    # Nagranie całej rozmowy (rozmówca + asystent) do pliku. Problem z nagrywaniem
    # nie może przerwać samej rozmowy, stąd osobna obsługa błędów.
    try:
        # Bez zgody na nagrywanie (ustawienie w konfiguratorze) zapisujemy tylko transkrypcję.
        if setup.record_calls and session.input.audio and session.output.audio:
            recorder = RecorderIO(agent_session=session)
            session.input.audio = recorder.record_input(session.input.audio)
            session.output.audio = recorder.record_output(session.output.audio)
            await recorder.start(output_path=RECORDINGS_DIR / recording_name)
    except Exception:
        logger.exception("nie udało się uruchomić nagrywania rozmowy %s", setup.call_id)
        recorder = None

    await _say_opening(session, setup)


def _missing_settings() -> list[str]:
    required = {
        "LIVEKIT_URL": settings.livekit_url,
        "LIVEKIT_API_KEY": settings.livekit_api_key,
        "LIVEKIT_API_SECRET": settings.livekit_api_secret,
        "GOOGLE_API_KEY": settings.google_api_key,
        "FISH_AUDIO_API_KEY": settings.fish_audio_api_key,
        "SONIOX_API_KEY": settings.soniox_api_key,
    }
    return [name for name, value in required.items() if not value]


if __name__ == "__main__":
    missing = _missing_settings()
    if missing:
        raise SystemExit(f"Brak konfiguracji w backend/.env: {', '.join(missing)}")
    cli.run_app(server)
