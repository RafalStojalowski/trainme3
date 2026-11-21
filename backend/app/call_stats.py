import datetime
import json
import re
import unicodedata

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.auth import get_current_manager
from app.database import get_db
from app.models import Booking, Call, User
from app.schemas import MAX_DB_ID, CallStatsOut, ReasonStat, TopicStat

# Statystyki rozmów asystentów: wyniki, godziny szczytu, najczęstsze pytania i powody niepowodzeń.
router = APIRouter(prefix="/api/calls", tags=["calls"])

STATS_LIMIT = 5000

FAILURE_LABELS = {
    "no_availability": "Brak wolnych pokoi w wybranym terminie",
    "not_completed": "Rozmówca zakończył rozmowę przed potwierdzeniem rezerwacji",
    "booking_error": "Błąd przy zapisie rezerwacji",
    "no_speech": "Cisza w słuchawce lub natychmiastowe rozłączenie",
    "assistant_offline": "Asystent był wyłączony",
    "limit_exceeded": "Wyczerpany limit minut",
}

# (klucz, nazwa, wyrażenie regularne na tekście bez polskich znaków i małymi literami)
TOPICS = [
    ("availability", "Dostępność i terminy", r"\bwoln|dostepn|\btermin|\bnocleg"),
    ("prices", "Ceny i koszty", r"\bcen[aeyoqu]\b|\bcenn|kosztuj|\bkoszt|\bile (za|placi)|oplat|\btani"),
    ("checkin", "Zameldowanie i wymeldowanie", r"zamelduj|wymelduj|check.?in|check.?out|o ktorej|od ktorej|do ktorej"),
    ("parking", "Parking", r"parking|parkowa|garaz|samochod"),
    ("pets", "Zwierzęta", r"\bpies|\bpsa\b|\bpsem|\bkot\b|\bkota\b|zwierz"),
    ("meals", "Śniadania i wyżywienie", r"sniadan|\bobiad|kolacj|wyzywien|jedzen|restaurac"),
    ("amenities", "Udogodnienia", r"wi.?fi|klimatyz|basen|sauna|telewiz|kuchni|balkon|udogodn|pralk|ogrzewan"),
    ("location", "Dojazd i lokalizacja", r"dojazd|dojecha|\badres|\bgdzie\b|lokaliz|centrum|dworzec|\bblisko"),
    ("change", "Zmiana lub anulowanie rezerwacji", r"anul|odwol|zmien|przeloz|\bzmian"),
    ("payments", "Płatności i faktury", r"platn|\bkart[aey]\b|gotowk|faktur|zaliczk|przelew|\bblik"),
    ("guests", "Dzieci i liczba osób", r"dzieci|dziecko|lozeczk|rodzin"),
    ("human", "Kontakt z człowiekiem", r"wlasciciel|recepcj|czlowiek|konsultant|pracownik|menedzer"),
]
_TOPIC_PATTERNS = [(key, label, re.compile(pattern)) for key, label, pattern in TOPICS]


def _normalize(text: str) -> str:
    text = text.lower().replace("ł", "l")
    return "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))


def classify_topics(user_texts: list[str]) -> dict[str, str]:
    """Tematy poruszone przez rozmówcę -> pierwsza wypowiedź, która o nim świadczy."""
    found: dict[str, str] = {}
    for text in user_texts:
        normalized = _normalize(text)
        for key, _label, pattern in _TOPIC_PATTERNS:
            if key not in found and pattern.search(normalized):
                found[key] = text
    return found


def user_texts(transcript_json: str) -> list[str]:
    try:
        turns = json.loads(transcript_json)
    except ValueError:
        return []
    return [turn.get("text", "") for turn in turns if turn.get("role") == "user" and turn.get("text")]


def resolve_outcome(call: Call, has_reservation: bool, user_turns: int) -> tuple[str | None, str | None]:
    """Wynik rozmowy: zapisany przez worker albo - dla starszych rozmów - wywnioskowany z danych."""
    if call.outcome:
        return call.outcome, call.failure_reason
    if call.status == "in_progress":
        return None, None
    if has_reservation:
        return "booked", None
    if user_turns == 0:
        return "failed", "no_speech"
    return "info", None


def _short(text: str, limit: int = 110) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


@router.get("/stats", response_model=CallStatsOut)
def get_call_stats(
    days: int = Query(30, ge=0, le=365, description="Okres w dniach; 0 = cały czas"),
    assistant_id: int | None = Query(None, ge=1, le=MAX_DB_ID),
    # Wynik Date.getTimezoneOffset() z przeglądarki (minuty); pozwala pokazać godziny szczytu w jej czasie.
    tz_offset: int = Query(0, ge=-840, le=840),
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    # Konta bez rozmów dostają przykładowe (tak jak na stronie podsumowań), żeby statystyki miały co pokazać.
    from app.assistants import _ensure_demo_data
    from app.calls import _ensure_demo_calls

    _ensure_demo_data(db, current_user)
    _ensure_demo_calls(db, current_user)

    query = select(Call).where(Call.user_id == current_user.id, Call.status != "in_progress")
    if days:
        cutoff = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None) - datetime.timedelta(days=days)
        query = query.where(Call.started_at >= cutoff)
    if assistant_id is not None:
        query = query.where(Call.assistant_id == assistant_id)
    calls = db.scalars(query.order_by(Call.started_at.desc()).limit(STATS_LIMIT)).all()

    with_reservation = set(
        db.scalars(
            select(Booking.call_id).where(Booking.call_id.in_([call.id for call in calls])).distinct()
        )
    )

    counts = {"booked": 0, "handoff": 0, "info": 0, "failed": 0}
    reasons: dict[str, int] = {}
    topic_counts: dict[str, int] = {}
    topic_examples: dict[str, str] = {}
    by_hour = [0] * 24
    answered_seconds = 0
    answered = 0

    for call in calls:
        texts = user_texts(call.transcript)
        outcome, reason = resolve_outcome(call, call.id in with_reservation, len(texts))
        if outcome in counts:
            counts[outcome] += 1
        if outcome == "failed":
            reasons[reason or "other"] = reasons.get(reason or "other", 0) + 1

        local_started = call.started_at - datetime.timedelta(minutes=tz_offset)
        by_hour[local_started.hour] += 1

        if call.status == "completed":
            answered += 1
            answered_seconds += call.duration_seconds

        # Calls are newest first, so the first example found for a topic is the most recent one.
        for key, text in classify_topics(texts).items():
            topic_counts[key] = topic_counts.get(key, 0) + 1
            topic_examples.setdefault(key, _short(text))

    labels = {key: label for key, label, _ in TOPICS}
    top_topics = [
        TopicStat(key=key, label=labels[key], count=count, example=topic_examples.get(key))
        for key, count in sorted(topic_counts.items(), key=lambda item: -item[1])
    ]
    failure_reasons = [
        ReasonStat(key=key, label=FAILURE_LABELS.get(key, "Inny powód"), count=count)
        for key, count in sorted(reasons.items(), key=lambda item: -item[1])
    ]

    return CallStatsOut(
        days=days,
        total=len(calls),
        booked=counts["booked"],
        handoff=counts["handoff"],
        info=counts["info"],
        failed=counts["failed"],
        avg_duration_seconds=round(answered_seconds / answered) if answered else 0,
        by_hour=by_hour,
        top_topics=top_topics,
        failure_reasons=failure_reasons,
    )
