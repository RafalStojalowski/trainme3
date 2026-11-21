"""Typy lokali: co jest zasobem, jak się go rezerwuje i jakim słownictwem mówimy o nim w UI i w rozmowie.

Konto ma jeden typ lokali (wybierany w konfiguratorze). Dane wszystkich typów leżą w tych samych tabelach
(locations → resources → bookings), a różnice opisuje definicja typu tutaj, w kodzie. Każdy lokal pamięta
swój typ - po zmianie typu konta lokale innego typu są ukryte, nie usunięte.
"""

import datetime
from dataclasses import dataclass
from typing import Literal

ACCOMMODATION = "accommodation"
RESTAURANT = "restaurant"
SERVICE_POINT = "service_point"
CLINIC = "clinic"

# "night" - rezerwacja na noce (od dnia przyjazdu do dnia wyjazdu);
# "slot" - rezerwacja na konkretną godzinę i czas trwania.
BookingUnit = Literal["night", "slot"]

# Godziny doby hotelowej: pobyt od dnia przyjazdu 15:00 do dnia wyjazdu 11:00. Dzięki temu wyjazd i przyjazd
# tego samego dnia się nie nakładają, a konflikty wszystkich typów sprawdza ten sam warunek na start_at/end_at.
CHECK_IN_TIME = datetime.time(15, 0)
CHECK_OUT_TIME = datetime.time(11, 0)

# Rezerwacje na godziny zaczynają się co tyle minut (9:00, 9:15, 9:30...).
SLOT_STEP_MINUTES = 15


@dataclass(frozen=True)
class VenueTypeDef:
    key: str
    label: str
    # False = widoczny w konfiguratorze jako "wkrótce", nie da się go jeszcze wybrać.
    available: bool
    unit: BookingUnit
    # Nazwa zasobu w UI: (liczba pojedyncza, liczba mnoga), np. ("pokój", "pokoje").
    resource_label: tuple[str, str]
    # Co oznaczają godziny z głównych informacji (noclegi: recepcja, reszta: lokal).
    hours_label: str
    # Rezerwacja dla kilku osób (pokój, stolik) - liczba osób ogranicza wybór zasobu.
    uses_party_size: bool
    # Rezerwuje się usługę o określonym czasie trwania (punkty usługowe, gabinety).
    uses_services: bool
    # Cena przypisana do zasobu (noclegi: za noc); w usługach cena jest przy usłudze.
    resource_has_price: bool
    # Domyślne nagrywanie rozmów - w gabinetach rozmowy mogą zawierać dane o zdrowiu (RODO, szczególna kategoria).
    records_calls_by_default: bool
    # Dodatkowe zasady rozmowy dla tego typu (prompt asystenta).
    conversation_rules: str = ""


MEDICAL_RULES = (
    "- Rozmowy mogą dotyczyć zdrowia. Nie dopytuj o objawy, choroby ani leczenie - do umówienia wizyty wystarczy "
    "rodzaj wizyty, termin oraz imię i nazwisko.\n"
    "- Jeśli rozmówca sam opisuje objawy, nie powtarzaj ich i nie oceniaj. Nie udzielaj porad medycznych.\n"
    "- W nagłym zagrożeniu zdrowia lub życia od razu poinformuj o numerze alarmowym 112 i zakończ temat wizyty."
)

VENUE_TYPES: tuple[VenueTypeDef, ...] = (
    VenueTypeDef(
        ACCOMMODATION, "Noclegi (hotele, apartamenty)", True, "night", ("pokój", "pokoje"), "Godziny pracy recepcji",
        uses_party_size=True, uses_services=False, resource_has_price=True, records_calls_by_default=True,
    ),
    VenueTypeDef(
        RESTAURANT, "Restauracje", True, "slot", ("stolik", "stoliki"), "Godziny otwarcia",
        uses_party_size=True, uses_services=False, resource_has_price=False, records_calls_by_default=True,
    ),
    VenueTypeDef(
        SERVICE_POINT, "Punkty usługowe", True, "slot", ("stanowisko", "stanowiska"), "Godziny otwarcia",
        uses_party_size=False, uses_services=True, resource_has_price=False, records_calls_by_default=True,
    ),
    VenueTypeDef(
        CLINIC, "Gabinety", True, "slot", ("specjalista", "specjaliści"), "Godziny przyjęć",
        uses_party_size=False, uses_services=True, resource_has_price=False, records_calls_by_default=False,
        conversation_rules=MEDICAL_RULES,
    ),
)
VENUE_TYPES_BY_KEY = {venue_type.key: venue_type for venue_type in VENUE_TYPES}


def stay_bounds(check_in: datetime.date, check_out: datetime.date) -> tuple[datetime.datetime, datetime.datetime]:
    """Pobyt (noclegi) zapisany jako przedział czasu rezerwacji."""
    return datetime.datetime.combine(check_in, CHECK_IN_TIME), datetime.datetime.combine(check_out, CHECK_OUT_TIME)
