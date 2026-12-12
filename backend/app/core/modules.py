"""Klocki systemu: rejestr dostępnych modułów i ich konfiguracja dla konkretnego konta.

Klient składa swój system wyłącznie z modułów zdefiniowanych tutaj. Wybór zapisujemy w tabeli
account_modules (jeden wiersz na konto i moduł). Brak wiersza oznacza ustawienie domyślne z rejestru,
więc konta sprzed wprowadzenia konfiguratora działają tak jak wcześniej.

Wyłączenie modułu niczego nie usuwa: dane zostają w bazie, są tylko ukryte (API zwraca 403,
asystent ich nie widzi) i wracają po ponownym włączeniu.
"""

import json
import math
from dataclasses import dataclass, field

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core.errors import ForbiddenError
from app.core.roles import DOCTOR, EMPLOYEE_ROLES
from app.core.venue_types import ACCOMMODATION, CLINIC, VENUE_TYPES_BY_KEY
from app.models import AccountModule, ClientUsage, Location, Resource, User
from app.schemas import MAX_ASSISTANTS, MINUTES_PER_ASSISTANT, VenueType

ASSISTANT = "assistant"
KNOWLEDGE = "knowledge"
VENUES = "venues"
RESERVATIONS = "reservations"
CLEANING = "cleaning"
PATIENT_CARDS = "patient_cards"


@dataclass(frozen=True)
class ModuleDef:
    key: str
    name: str
    description: str
    # Moduł podstawowy - zawsze włączony, nie da się go wyłączyć.
    core: bool = False
    default_enabled: bool = True
    requires: tuple[str, ...] = ()
    # Puste = moduł pasuje do każdego typu lokali.
    venue_types: tuple[str, ...] = ()
    # Moduł działa tylko wtedy, gdy lokale mają pokoje (noclegi bez pokoi - rezerwacja na cały lokal).
    requires_rooms: bool = False


MODULES: tuple[ModuleDef, ...] = (
    ModuleDef(
        ASSISTANT,
        "Wirtualny asystent",
        "Asystenci głosowi odbierający telefony. Każdy asystent to 500 minut rozmów w puli konta.",
        core=True,
    ),
    ModuleDef(
        KNOWLEDGE,
        "Baza wiedzy",
        "Dodatkowe informacje dla asystentów (zasady, godziny, cennik usług). Bez tego modułu asystent "
        "zna tylko dane lokali.",
    ),
    ModuleDef(
        VENUES,
        "Lokale",
        "Lista lokali i ich zasobów. Każda zmiana od razu trafia do wiedzy asystenta - jest pobierana "
        "z bazy przed każdym połączeniem.",
    ),
    ModuleDef(
        RESERVATIONS,
        "Kalendarz i rezerwacje",
        "Kalendarz, lista rezerwacji i przyjmowanie rezerwacji przez asystenta w rozmowie.",
        requires=(VENUES,),
    ),
    ModuleDef(
        CLEANING,
        "Serwis sprzątający",
        "Stan sprzątania pokoi, konta dla ekipy sprzątającej i blokada pokoi czekających na sprzątanie.",
        requires=(VENUES,),
        venue_types=(ACCOMMODATION,),
        requires_rooms=True,
    ),
    ModuleDef(
        PATIENT_CARDS,
        "Karta pacjenta",
        "Dokument do każdej wizyty umówionej przez asystenta: dane z rezerwacji do uzupełnienia i pobrania jako PDF. "
        "Przycisk znajdziesz w raporcie z rozmowy.",
        default_enabled=False,
        requires=(RESERVATIONS,),
        venue_types=(CLINIC,),
    ),
)
MODULES_BY_KEY = {module.key: module for module in MODULES}


# Konfiguracja modułów zapisywana w kolumnie account_modules.config (JSON).
class AssistantModuleConfig(BaseModel):
    assistant_count: int = Field(ge=1, le=MAX_ASSISTANTS)
    # None = domyślnie dla typu lokali (gabinety: bez nagrywania, bo rozmowy mogą dotyczyć zdrowia).
    record_calls: bool | None = None


class VenuesModuleConfig(BaseModel):
    venue_type: VenueType = ACCOMMODATION
    # Tylko noclegi: False = lokale nie mają pokoi, rezerwuje się cały lokal (pojemność i cena przy lokalu).
    use_rooms: bool = True


class ReservationsModuleConfig(BaseModel):
    # True = rezerwacja przyjęta przez asystenta czeka na potwierdzenie właściciela (termin jest już zablokowany).
    require_confirmation: bool = True


@dataclass
class Workspace:
    """Efektywna konfiguracja konta: co jest włączone i z jakimi ustawieniami."""

    owner_id: int | None
    # Moduły faktycznie działające (z uwzględnieniem zależności i typu lokali).
    enabled: frozenset[str] = field(default_factory=frozenset)
    # Wybór klienta, zanim zastosujemy zależności - pokazywany w konfiguratorze.
    chosen: dict[str, bool] = field(default_factory=dict)
    assistant_count: int = 1
    venue_type: str = ACCOMMODATION
    require_confirmation: bool = True
    record_calls_choice: bool | None = None
    use_rooms_choice: bool = True

    def has(self, key: str) -> bool:
        return key in self.enabled

    @property
    def minutes_included(self) -> int:
        return self.assistant_count * MINUTES_PER_ASSISTANT

    @property
    def use_rooms(self) -> bool:
        """Pokoje wyłączyć można tylko w noclegach - w pozostałych branżach zasoby (stoliki, stanowiska) są zawsze."""
        return self.venue_type != ACCOMMODATION or self.use_rooms_choice

    @property
    def record_calls(self) -> bool:
        if self.record_calls_choice is not None:
            return self.record_calls_choice
        return VENUE_TYPES_BY_KEY[self.venue_type].records_calls_by_default


def owner_id_for(user: User) -> int | None:
    """Czyj system widzi użytkownik: pracownik (sprzątający, lekarz) - pracodawcy, pozostali - własny."""
    return user.employer_id if user.role in EMPLOYEE_ROLES else user.id


def _parse(model: type[BaseModel], raw: str | None) -> BaseModel | None:
    if not raw:
        return None
    try:
        return model.model_validate_json(raw)
    except ValidationError:
        # Zapis sprzed zmiany schematu - wracamy do wartości domyślnej zamiast zrywać działanie konta.
        return None


def _default_assistant_count(db: DbSession, owner_id: int) -> int:
    # Konta sprzed konfiguratora: liczba asystentów wynika z dotychczasowej puli minut.
    usage = db.scalar(select(ClientUsage).where(ClientUsage.user_id == owner_id))
    if not usage or usage.minutes_included <= 0:
        return 1
    return min(MAX_ASSISTANTS, max(1, math.ceil(usage.minutes_included / MINUTES_PER_ASSISTANT)))


def resolve_enabled(chosen: dict[str, bool], venue_type: str, use_rooms: bool = True) -> frozenset[str]:
    enabled: set[str] = set()
    # Rejestr jest uporządkowany tak, że zależności stoją przed modułami, które ich wymagają.
    for module in MODULES:
        if not (module.core or chosen.get(module.key, module.default_enabled)):
            continue
        if any(required not in enabled for required in module.requires):
            continue
        if module.venue_types and venue_type not in module.venue_types:
            continue
        if module.requires_rooms and not use_rooms:
            continue
        enabled.add(module.key)
    return frozenset(enabled)


def load_workspace(db: DbSession, owner_id: int | None) -> Workspace:
    if owner_id is None:
        # Np. sprzątający bez pracodawcy - nie ma czyjego systemu pokazać.
        return Workspace(owner_id=None)

    rows = {row.module_key: row for row in db.scalars(select(AccountModule).where(AccountModule.user_id == owner_id))}

    chosen = {
        module.key: True if module.core else (rows[module.key].enabled if module.key in rows else module.default_enabled)
        for module in MODULES
    }

    assistant_row = rows.get(ASSISTANT)
    assistant_config = _parse(AssistantModuleConfig, assistant_row.config if assistant_row else None)
    assistant_count = (
        assistant_config.assistant_count if assistant_config else _default_assistant_count(db, owner_id)
    )

    venues_row = rows.get(VENUES)
    venues_config = _parse(VenuesModuleConfig, venues_row.config if venues_row else None)
    venue_type = venues_config.venue_type if venues_config else ACCOMMODATION
    use_rooms = venue_type != ACCOMMODATION or (venues_config.use_rooms if venues_config else True)

    reservations_row = rows.get(RESERVATIONS)
    reservations_config = _parse(ReservationsModuleConfig, reservations_row.config if reservations_row else None)

    return Workspace(
        owner_id=owner_id,
        enabled=resolve_enabled(chosen, venue_type, use_rooms),
        chosen=chosen,
        assistant_count=assistant_count,
        venue_type=venue_type,
        require_confirmation=reservations_config.require_confirmation if reservations_config else True,
        record_calls_choice=assistant_config.record_calls if assistant_config else None,
        use_rooms_choice=venues_config.use_rooms if venues_config else True,
    )


def workspace_for(db: DbSession, user: User) -> Workspace:
    workspace = load_workspace(db, owner_id_for(user))
    # Konto lekarza działa tylko w systemie skonfigurowanym jako gabinet.
    if user.role == DOCTOR and workspace.venue_type != CLINIC:
        return Workspace(owner_id=None)
    return workspace


def save_module(db: DbSession, owner_id: int, key: str, enabled: bool, config: BaseModel | None = None) -> None:
    row = db.scalar(select(AccountModule).where(AccountModule.user_id == owner_id, AccountModule.module_key == key))
    if not row:
        row = AccountModule(user_id=owner_id, module_key=key)
        db.add(row)
    row.enabled = enabled
    row.config = json.dumps(config.model_dump()) if config else None


def ensure_module(db: DbSession, user: User, key: str) -> None:
    """Moduł musi być włączony w systemie konta - inaczej odmowa dostępu."""
    if not workspace_for(db, user).has(key):
        raise ForbiddenError("Module not enabled")


def location_conditions(owner_id: int | None, venue_type: str) -> list:
    """Warunki SQL: lokale właściciela w aktualnym typie konta. Lokale innych typów są ukryte (nie usunięte)."""
    return [Location.user_id == owner_id, Location.venue_type == venue_type]


def visible_location_conditions(db: DbSession, user: User) -> list:
    workspace = workspace_for(db, user)
    return location_conditions(workspace.owner_id, workspace.venue_type)


# --- Noclegi bez pokoi: rezerwacja na cały lokal ---
# Każdy lokal noclegowy może mieć jeden zasób „cały lokal” (Resource.is_whole_location). W trybie bez pokoi
# system i asystent widzą tylko te zasoby, w trybie z pokojami - tylko pokoje. Nic nie jest usuwane, a
# rezerwacje obu rodzajów blokują się nawzajem (Booking.overlapping).
WHOLE_LOCATION_NAME = "Cały lokal"


def resource_mode_condition(workspace: Workspace):
    """Warunek SQL: zasoby widoczne w aktualnym trybie konta (pokoje albo „cały lokal”)."""
    return Resource.is_whole_location.is_(not workspace.use_rooms)


def mode_resources(resources: list[Resource], workspace: Workspace) -> list[Resource]:
    return [resource for resource in resources if resource.is_whole_location != workspace.use_rooms]


def ensure_whole_location_resources(db: DbSession, owner_id: int) -> None:
    """Dokłada zasób „cały lokal” lokalom noclegowym, które go jeszcze nie mają (bez commit).
    Pojemność i cena startowo wynikają z pokoi: największy pokój i najtańsza noc."""
    locations = db.scalars(
        select(Location).where(Location.user_id == owner_id, Location.venue_type == ACCOMMODATION)
    ).all()
    for location in locations:
        rooms = [resource for resource in location.resources if not resource.is_whole_location]
        if len(rooms) < len(location.resources):
            continue
        db.add(
            Resource(
                location_id=location.id,
                name=WHOLE_LOCATION_NAME,
                capacity=max((room.capacity for room in rooms), default=2),
                price=min((room.price for room in rooms), default=0),
                is_whole_location=True,
            )
        )
    db.flush()
