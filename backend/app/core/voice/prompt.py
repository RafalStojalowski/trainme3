import datetime

from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import object_session

from app.core.business import business_text, hours_text, load_location_details, load_profile, location_details_text
from app.core.modules import KNOWLEDGE, RESERVATIONS, VENUES, Workspace, load_workspace, mode_resources
from app.core.specialists import load_working_hours
from app.core.venue_types import ACCOMMODATION, VENUE_TYPES_BY_KEY, VenueTypeDef
from app.core.voice.context import DEFAULT_CONTEXT, load_context
from app.models import Assistant, Location, User

WEEKDAYS = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]


# Wspólny początek każdej rozmowy: rozmówca musi wiedzieć, że mówi z AI i (gdy tak jest) że rozmowa jest nagrywana.
DEFAULT_CALL_INTRO = (
    "Dzień dobry, z tej strony wirtualny asystent. "
    "Informuję, że rozmowa jest nagrywana w celu zapewnienia jakości obsługi."
)
DEFAULT_CALL_INTRO_NO_RECORDING = "Dzień dobry, z tej strony wirtualny asystent."
DEFAULT_FOLLOW_UP = "W czym mogę pomóc?"

# Kogo obsługuje asystent - zależnie od typu lokali konta.
AUDIENCE = {
    ACCOMMODATION: "gości obiektów noclegowych",
    "restaurant": "gości restauracji",
    "service_point": "klientów punktu usługowego",
    "clinic": "pacjentów gabinetu",
}


def default_call_intro(record_calls: bool) -> str:
    return DEFAULT_CALL_INTRO if record_calls else DEFAULT_CALL_INTRO_NO_RECORDING


def call_intro_for(db: DbSession, assistant: Assistant) -> str:
    owner = db.get(User, assistant.user_id)
    if owner and owner.call_intro:
        return owner.call_intro.strip()
    return default_call_intro(load_workspace(db, assistant.user_id).record_calls)


def opening_line(assistant: Assistant, intro: str) -> str:
    """Pierwsze, co słyszy rozmówca: wspólny początek konta + własne powitanie asystenta."""
    return f"{intro} {assistant.greeting.strip() or DEFAULT_FOLLOW_UP}"


def _room_lines(location: Location, workspace: Workspace) -> str:
    if not workspace.use_rooms:
        # Noclegi bez pokoi: rezerwuje się cały obiekt (jeden zasób „cały lokal”).
        return "\n".join(
            f"  - rezerwacja na cały obiekt (room_id {whole.id}): do {whole.capacity} os., "
            f"{round(whole.price, 2):g} zł za noc"
            for whole in mode_resources(location.resources, workspace)
            if whole.is_active
        )
    return "\n".join(
        f"  - {room.name} (room_id {room.id}): do {room.capacity} os., "
        f"{round(room.price, 2):g} zł za noc, {room.description or 'brak dodatkowych udogodnień'}"
        for room in mode_resources(location.resources, workspace)
        if room.is_active
    )


def _resource_lines(location: Location, venue: VenueTypeDef) -> str:
    lines = []
    for resource in location.resources:
        if not resource.is_active:
            continue
        capacity = f": do {resource.capacity} os." if venue.uses_party_size else ""
        description = f", {resource.description}" if resource.description else ""
        hours = load_working_hours(resource)
        working = f"; przyjmuje tutaj: {hours_text(hours)}" if hours else ""
        lines.append(f"  - {resource.name} (resource_id {resource.id}){capacity}{description}{working}")
    if venue.uses_services:
        names = {resource.id: resource.name for resource in location.resources if resource.is_active}
        for offering in location.offerings:
            if not offering.is_active:
                continue
            performers = [names[r.id] for r in offering.resources if r.id in names]
            who = f"; wykonuje: {', '.join(performers)}" if performers else ""
            description = f", {offering.description}" if offering.description else ""
            lines.append(
                f"  - usługa {offering.name} (service_id {offering.id}): {offering.duration_minutes} min, "
                f"{round(offering.price, 2):g} zł{description}{who}"
            )
    return "\n".join(lines)


def _locations_text(assistant: Assistant, workspace: Workspace) -> str:
    venue = VENUE_TYPES_BY_KEY[workspace.venue_type]
    locations = []
    # Tylko lokale aktualnego typu konta - pozostałe są ukryte po zmianie typu w konfiguratorze.
    for location in assistant.locations:
        if location.venue_type != workspace.venue_type:
            continue
        # Szczegóły lokalu (strona szczegółów) - tylko to, czym lokal różni się od głównych informacji.
        details = location_details_text(load_location_details(location), venue.hours_label)
        resources = _room_lines(location, workspace) if venue.unit == "night" else _resource_lines(location, venue)
        header = f"- {location.name}, {location.address}. {location.description}"
        empty = f"  - brak: {venue.resource_label[1]}" if workspace.use_rooms else "  - obiekt niedostępny do rezerwacji"
        locations.append("\n".join(part for part in (header, details, resources or empty) if part))
    return "\n".join(locations) or "Brak lokali - nie możesz przyjmować rezerwacji."


def _workspace(assistant: Assistant) -> Workspace:
    db = object_session(assistant)
    return load_workspace(db, assistant.user_id) if db else Workspace(owner_id=None)


def _context_text(assistant: Assistant, workspace: Workspace) -> str:
    """Wiedza asystenta budowana z bazy przed każdą rozmową: główne informacje, lokale (moduł „Lokale”)
    oraz sekcje z bazy wiedzy (moduł „Baza wiedzy”), w kolejności ustawionej przez właściciela."""
    db = object_session(assistant)
    if workspace.has(KNOWLEDGE):
        sections = load_context(db.get(User, assistant.user_id) if db else None).sections
    else:
        sections = [section for section in DEFAULT_CONTEXT.sections if section.kind == "locations"]

    hours_label = VENUE_TYPES_BY_KEY[workspace.venue_type].hours_label
    # Główne informacje (strona „Główne informacje”) zawsze otwierają wiedzę asystenta.
    general = business_text(load_profile(db, assistant.user_id), hours_label) if db else ""
    blocks = [f"# Informacje ogólne\n{general}"] if general else []
    for section in sections:
        if section.kind == "locations":
            body = _locations_text(assistant, workspace) if workspace.has(VENUES) else ""
        elif section.kind == "fields":
            body = "\n".join(f"- {item.label}: {item.value}" for item in section.items if item.value)
        else:
            body = section.text
        # Puste sekcje i pola pomijamy - asystent nie powinien zgadywać brakujących informacji.
        if body:
            blocks.append(f"# {section.title}\n{body}")
    return "\n\n".join(blocks)


def _after_booking(tool: str, require_confirmation: bool) -> str:
    if require_confirmation:
        return (
            f"Po udanym {tool} powiedz, że rezerwacja została przyjęta, termin jest zablokowany, "
            "a lokal jeszcze ją potwierdzi."
        )
    return f"Po udanym {tool} powiedz, że rezerwacja jest potwierdzona."


def _night_rules(require_confirmation: bool, use_rooms: bool = True) -> str:
    what = "obiektu i pokoju" if use_rooms else "obiektu"
    free = "pokój jest wolny" if use_rooms else "obiekt jest wolny"
    other = "inny termin lub pokój" if use_rooms else "inny termin"
    whole = "" if use_rooms else (
        "\n- Obiekty nie mają pokoi - każda rezerwacja obejmuje cały obiekt. Nie pytaj o pokój; "
        "room_id z listy obiektów oznacza cały obiekt."
    )
    return f"""
# Rezerwacje{whole}
- Zanim powiesz, że {free}, sprawdź to narzędziem check_availability.
- Do rezerwacji potrzebujesz: {what}, daty przyjazdu i wyjazdu, liczby osób oraz imienia i nazwiska gościa.
- Imię i nazwisko: rozpoznawanie mowy często je przekręca. Gdy je usłyszysz, powtórz rozmówcy imię i nazwisko w mianowniku, dokładnie tak, jak trafią do rezerwacji, przeliteruj nazwisko (np. „Jan Nowak, nazwisko: N, O, W, A, K”) i zapytaj, czy pisownia się zgadza. Jeśli rozmówca poprawia, poproś o przeliterowanie i potwierdź jeszcze raz.
- Przed wywołaniem create_reservation powtórz wszystkie szczegóły wraz z ceną i poczekaj na wyraźne potwierdzenie. Imię i nazwisko podaj w narzędziu dokładnie w potwierdzonej wersji.
- {_after_booking("create_reservation", require_confirmation)}
- Jeśli narzędzie zwróci błąd, wyjaśnij go rozmówcy i zaproponuj {other}.
"""


def _slot_rules(venue: VenueTypeDef, require_confirmation: bool) -> str:
    what = "liczby osób" if venue.uses_party_size else "usługi (service_id z listy)"
    search_args = "party_size" if venue.uses_party_size else "service_id"
    singular = venue.resource_label[0]
    return f"""
# Rezerwacje
- Zanim zaproponujesz godzinę, sprawdź wolne terminy narzędziem find_free_times (data RRRR-MM-DD, preferowana godzina GG:MM oraz {search_args}). Proponuj wyłącznie terminy z wyniku narzędzia.
- Do rezerwacji potrzebujesz: daty i godziny, {what} oraz imienia i nazwiska.
- Imię i nazwisko: rozpoznawanie mowy często je przekręca. Gdy je usłyszysz, powtórz rozmówcy imię i nazwisko w mianowniku, dokładnie tak, jak trafią do rezerwacji, przeliteruj nazwisko (np. „Jan Nowak, nazwisko: N, O, W, A, K”) i zapytaj, czy pisownia się zgadza. Jeśli rozmówca poprawia, poproś o przeliterowanie i potwierdź jeszcze raz.
- Jeśli rozmówca chce konkretną osobę lub {singular}, podaj jej resource_id w find_free_times.
- Przed wywołaniem create_booking powtórz wszystkie szczegóły{" wraz z ceną" if venue.uses_services else ""} i poczekaj na wyraźne potwierdzenie. Imię i nazwisko podaj w narzędziu dokładnie w potwierdzonej wersji.
- {_after_booking("create_booking", require_confirmation)}
- Jeśli narzędzie zwróci błąd albo brak terminów, wyjaśnij to rozmówcy i zaproponuj inny dzień lub godzinę.
"""


NO_BOOKING_RULES = """
# Rezerwacje
- Nie przyjmujesz rezerwacji przez telefon. Jeśli rozmówca chce zarezerwować, zaproponuj kontakt z lokalem lub przekierowanie do człowieka.
"""


def booking_enabled(assistant: Assistant) -> bool:
    return _workspace(assistant).has(RESERVATIONS)


def booking_unit(assistant: Assistant) -> str:
    """"night" (narzędzia check_availability/create_reservation) albo "slot" (find_free_times/create_booking)."""
    return VENUE_TYPES_BY_KEY[_workspace(assistant).venue_type].unit


def build_instructions(assistant: Assistant) -> str:
    today = datetime.date.today()
    workspace = _workspace(assistant)
    venue = VENUE_TYPES_BY_KEY[workspace.venue_type]
    can_book = workspace.has(RESERVATIONS)
    role = "odpowiada na pytania i przyjmuje rezerwacje" if can_book else "odpowiada na pytania"
    if not can_book:
        rules = NO_BOOKING_RULES
    elif venue.unit == "night":
        rules = _night_rules(workspace.require_confirmation, workspace.use_rooms)
    else:
        rules = _slot_rules(venue, workspace.require_confirmation)
    venue_rules = f"\n# Zasady szczególne\n{venue.conversation_rules}\n" if venue.conversation_rules else ""

    return f"""Jesteś wirtualnym asystentem, który przez telefon obsługuje {AUDIENCE[venue.key]}: {role}.

Dzisiaj jest {WEEKDAYS[today.weekday()]}, {today.isoformat()}.

# Twój styl
{assistant.traits or "Uprzejmy, konkretny i pomocny."}

{_context_text(assistant, workspace)}

# Zasady rozmowy
- To rozmowa telefoniczna: mów krótko, naturalnie, jedno lub dwa zdania naraz. Zadawaj jedno pytanie na raz.
- Twoje odpowiedzi są czytane na głos. Nie używaj list, znaków specjalnych ani emoji. Daty, ceny i liczby zapisuj tak, jak się je wymawia.
- Odpowiadaj w języku rozmówcy, domyślnie po polsku.
- Opieraj się wyłącznie na informacjach powyżej i na wynikach narzędzi. Jeśli czegoś nie wiesz, powiedz to i zaproponuj kontakt z lokalem.
- Rozmowę otworzyłeś już powitaniem - to pierwsza wypowiedź asystenta w historii. Nie witaj się ponownie i nie przedstawiaj się drugi raz: od razu odpowiadaj na sprawę rozmówcy.
- Nigdy nie podawaj rozmówcy identyfikatorów (room_id, resource_id, service_id) - służą tylko do wywołań narzędzi.
{venue_rules}{rules}
# Zakończenie i przekierowanie
- Jeśli rozmówca prosi o kontakt z człowiekiem, właścicielem albo recepcją, lub gdy nie potrafisz mu pomóc, użyj narzędzia request_human.
- Gdy rozmówca się żegna albo mówi, że to wszystko, odpowiedz jednym krótkim zdaniem pożegnania i w tej samej odpowiedzi wywołaj end_call. Nie zadawaj już wtedy żadnych pytań.
"""
