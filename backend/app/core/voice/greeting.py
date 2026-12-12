"""Powitanie wypowiada system - dokładnie tak, jak ustawił je właściciel. Model nie może witać się drugi raz.

Sama zasada w instrukcji nie daje gwarancji (model lubi odpowiedzieć „Dzień dobry” na „dzień dobry”), dlatego
ponowne powitanie z początku odpowiedzi wycinamy, zanim trafi do syntezy mowy i transkrypcji.
"""

import re

from app.core.voice.prompt import DEFAULT_FOLLOW_UP

ENGLISH_FOLLOW_UP = "How can I help you?"
# Dłuższego początku odpowiedzi nie wstrzymujemy - rozmówca czekałby w ciszy.
MAX_HELD_CHARS = 240

# Zwroty, które stoją też samodzielnie przed dalszą częścią zdania („Dzień dobry w czym mogę pomóc”).
_PHRASES = ("dzień dobry", "dobry wieczór", "good morning", "good afternoon", "good evening")
# Pozostałe uznajemy za powitanie przed znakiem przestankowym albo w zdaniu „Witamy w gabinecie...”.
_WORDS = ("witam", "witamy", "witaj", "cześć", "hej", "halo", "hello", "hi")
_GREETINGS = _PHRASES + _WORDS

_END = r"(?:\s*[,.!…–-]+\s*|\s*$)"
_GREETING = re.compile(
    rf"\s*(?:(?:{'|'.join(_PHRASES)})\b(?:{_END}|\s+)"
    rf"|(?:{'|'.join(_WORDS)})\b(?:\s+(?:pana|panią|pani|panu|państwa|serdecznie|ponownie|again|there))*{_END}"
    rf"|(?:witam|witamy)\s+(?:w|we|na)\b[^.!?]*(?:[.!]\s*|$))",
    re.IGNORECASE,
)
# Ponowne przedstawienie się zaraz po powitaniu: „Z tej strony wirtualny asystent.”
_INTRODUCTION = re.compile(
    r"\s*(?:z tej strony|tu|tutaj|mówi|nazywam się|jestem|this is|i am|i'm)\b[^.!?]*\b(?:asystent|assistant)[^.!?]*(?:[.!]\s*|$)",
    re.IGNORECASE,
)


def strip_greeting(text: str) -> str:
    """Tekst bez powitania (i przedstawienia się) na początku. Pusty, gdy odpowiedź była samym powitaniem."""
    rest = text
    while match := _GREETING.match(rest):
        rest = rest[match.end() :]
    if rest == text:
        return text
    if introduction := _INTRODUCTION.match(rest):
        rest = rest[introduction.end() :]
    return rest[:1].upper() + rest[1:]


def _may_greet(text: str) -> bool:
    """Tekst jest początkiem powitania („Dzień do...”) albo zdaniem, które się od niego zaczyna."""
    start = text.lstrip().lower()
    return any(
        greeting.startswith(start) or re.match(rf"{greeting}\b", start) for greeting in _GREETINGS
    )


class GreetingFilter:
    """strip_greeting dla odpowiedzi, która przychodzi od modelu po kawałku.

    Wstrzymuje tylko tekst, który wygląda na powitanie, i to do końca pierwszego zdania po nim."""

    def __init__(self) -> None:
        self._held = ""
        self._released = False

    def feed(self, text: str) -> str:
        if self._released:
            return text
        self._held += text
        if _may_greet(self._held) and len(self._held) < MAX_HELD_CHARS:
            rest = strip_greeting(self._held)
            # Czekamy na pierwsze pełne zdanie po powitaniu; synteza mowy i tak czyta całymi zdaniami.
            if not re.search(r"[.!?]", rest):
                return ""
        return self._release()

    def finish(self, use_follow_up: bool = True) -> str:
        """Reszta tekstu po zakończeniu odpowiedzi. Samo powitanie zamienia się w pytanie o sprawę."""
        if self._released or not self._held.strip():
            return ""
        held = self._held
        return self._release() or (_follow_up(held) if use_follow_up else "")

    def _release(self) -> str:
        self._released = True
        return strip_greeting(self._held)


def _follow_up(greeting: str) -> str:
    english = re.match(r"\s*(?:good|hello|hi)\b", greeting, re.IGNORECASE)
    return ENGLISH_FOLLOW_UP if english else DEFAULT_FOLLOW_UP


def clean_reply(text: str) -> str:
    """Cała odpowiedź naraz - rozmowa testowa w panelu."""
    return (strip_greeting(text) or _follow_up(text)) if text.strip() else text
