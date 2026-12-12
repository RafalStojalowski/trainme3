from datetime import date, datetime, time
from typing import Annotated, Literal

from fastapi import Path
from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, model_validator

from app.core.roles import AssignableRole, Role

# Identyfikator wiersza: dodatni i mieszczący się w 64-bitowym INTEGER SQLite
# (większa liczba kończyłaby się OverflowError i odpowiedzią 500 zamiast 422).
MAX_DB_ID = 2**63 - 1
DbId = Annotated[int, Field(ge=1, le=MAX_DB_ID)]
# To samo dla identyfikatorów w ścieżce URL.
PathId = Annotated[int, Path(ge=1, le=MAX_DB_ID)]


class InputModel(BaseModel):
    """Baza każdego schematu przyjmowanego od klienta - nieznane pola odrzucamy (422)."""

    model_config = ConfigDict(extra="forbid")


class GreetingOut(BaseModel):
    text: str

    model_config = {"from_attributes": True}


class UserCreate(InputModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class UserLogin(InputModel):
    email: EmailStr
    # Limit długości: Argon2 na wielomegabajtowym "haśle" to tani sposób na przeciążenie serwera.
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdate(InputModel):
    full_name: str = Field(min_length=1, max_length=255)


class PasswordChange(InputModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    role: Role
    employer_id: int | None = None

    model_config = {"from_attributes": True}


class LocationOut(BaseModel):
    id: int
    name: str
    address: str
    description: str
    latitude: float
    longitude: float

    model_config = {"from_attributes": True}


class BookingOut(BaseModel):
    id: int
    guest_name: str
    start_at: datetime
    end_at: datetime
    # Dzień rozpoczęcia i zakończenia (noclegi: przyjazd i wyjazd).
    check_in: date
    check_out: date

    model_config = {"from_attributes": True}


class ResourceOut(BaseModel):
    id: int
    name: str
    capacity: int
    price: float
    description: str
    is_active: bool = True
    # Tylko noclegi: po wymeldowaniu gościa, do czasu posprzątania - pokój nie przyjmie pobytu rozpoczynającego się teraz.
    needs_cleaning: bool = False
    current_booking: BookingOut | None = None
    # Tylko gabinety: osoba, do której należy ten zasób.
    specialist_id: int | None = None
    # Wszystkie rezerwacje zasobu, także minione - od nich zależy ostrzeżenie przy usuwaniu.
    booking_count: int = 0

    model_config = {"from_attributes": True}


class BookingDetailOut(BaseModel):
    id: int
    guest_name: str
    start_at: datetime
    end_at: datetime
    check_in: date
    check_out: date
    party_size: int | None = None
    offering_id: int | None = None
    offering_name: str | None = None
    resource_id: int
    resource_name: str
    location_id: int
    location_name: str
    assistant_id: int | None = None
    assistant_name: str | None = None
    guest_phone: str | None = None
    status: str = "confirmed"
    call_id: int | None = None


class ResourceOption(BaseModel):
    id: int
    name: str
    location_id: int
    location_name: str
    description: str = ""
    is_active: bool = True


class NightBookingWrite(InputModel):
    """Rezerwacja na noce (noclegi)."""

    kind: Literal["night"]
    resource_id: DbId
    guest_name: str = Field(min_length=1, max_length=255)
    guest_phone: str | None = Field(default=None, max_length=32)
    check_in: date
    check_out: date


class SlotBookingWrite(InputModel):
    """Rezerwacja na godzinę (restauracje, punkty usługowe, gabinety). Koniec wynika z długości rezerwacji
    lokalu albo z czasu trwania usługi."""

    kind: Literal["slot"]
    resource_id: DbId
    guest_name: str = Field(min_length=1, max_length=255)
    guest_phone: str | None = Field(default=None, max_length=32)
    start_at: datetime
    party_size: int | None = Field(default=None, ge=1, le=50)
    offering_id: DbId | None = None


# Rodzaj rezerwacji rozpoznajemy po polu "kind" - musi zgadzać się z typem lokali konta.
BookingWrite = Annotated[NightBookingWrite | SlotBookingWrite, Field(discriminator="kind")]


class RoomCleaningStateUpdate(InputModel):
    needs_cleaning: bool


class ResourceActiveUpdate(InputModel):
    is_active: bool


class ResourceCreate(InputModel):
    name: str = Field(min_length=1, max_length=255)
    capacity: int = Field(ge=1, le=20)
    price: float = Field(ge=0, le=1_000_000)
    description: str = Field(default="", max_length=500)


class LocationDetailOut(LocationOut):
    resources: list[ResourceOut]


class LocationCreate(InputModel):
    name: str = Field(min_length=1, max_length=255)
    address: str = Field(default="", max_length=255)
    description: str = Field(default="", max_length=500)
    latitude: float = Field(default=52.2297, ge=-90, le=90)
    longitude: float = Field(default=21.0122, ge=-180, le=180)


class AssistantOut(BaseModel):
    """Asystent konta. Jeden na konto - liczba asystentów z konfiguratora wyznacza tylko pulę minut."""

    id: int
    status: str
    voice: str
    phone_number: str | None
    traits: str
    minutes_used: int

    model_config = {"from_attributes": True}


# Numer w formacie E.164, np. +48221234567. Pusty string z formularza traktujemy jak brak numeru.
PhoneNumber = Annotated[
    Annotated[str, Field(pattern=r"^\+[1-9]\d{6,14}$")] | None,
    BeforeValidator(lambda v: (v.strip() or None) if isinstance(v, str) else v),
]


class AssistantUpdate(InputModel):
    # Bez nazwy i głosu: asystent jest jeden na konto, a dostępny jest tylko głos „Wojciech”.
    status: Literal["active", "offline"] | None = None
    phone_number: PhoneNumber = None
    traits: str | None = Field(default=None, max_length=2000)


class IntegrationStatusOut(BaseModel):
    livekit: bool
    gemini: bool
    fish_audio: bool
    soniox: bool


class TestCallOut(BaseModel):
    url: str
    token: str


class TestInfoOut(BaseModel):
    # Wstęp (informacja o asystencie i nagrywaniu) - rozmówca nie może go przerwać.
    intro: str
    greeting: str
    instructions: str


class TestMessage(InputModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=2000)


class TestChatIn(InputModel):
    messages: list[TestMessage] = Field(min_length=1, max_length=60)


class TestToolCallOut(BaseModel):
    name: str
    args: dict
    result: dict | list


class TestChatOut(BaseModel):
    reply: str
    llm_ms: int
    tool_calls: list[TestToolCallOut]
    ended: bool


class TestSpeechIn(InputModel):
    text: str = Field(min_length=1, max_length=1000)


class CallTurn(BaseModel):
    role: str
    text: str


class LiveCallOut(BaseModel):
    """Trwająca rozmowa - podgląd na żywo na stronie asystenta."""

    id: int
    caller_number: str | None
    started_at: datetime
    is_test: bool
    transcript: list[CallTurn]


class CallOut(BaseModel):
    id: int
    assistant_id: int | None
    assistant_name: str | None
    caller_number: str | None
    status: str
    started_at: datetime
    ended_at: datetime | None
    duration_seconds: int
    transcript: list[CallTurn]
    has_recording: bool = False
    # "booked" | "handoff" | "info" | "failed"; dla "failed" - powód (patrz app/core/call_stats.py)
    outcome: str | None = None
    failure_reason: str | None = None
    # Rezerwacje przyjęte w tej rozmowie (do potwierdzenia) albo z niej utworzone.
    bookings: list[BookingDetailOut] = []


class CallReportOut(BaseModel):
    """Zakończona rozmowa na liście raportów (bez transkrypcji)."""

    call_id: int
    assistant_name: str | None
    caller_number: str | None
    is_test: bool
    started_at: datetime
    ended_at: datetime | None
    duration_seconds: int
    outcome: str | None = None
    failure_label: str | None = None
    # "missing" = rozmowa sprzed wprowadzenia raportów; "empty" = rozmówca nic nie powiedział.
    summary_status: Literal["pending", "ready", "failed", "missing", "empty"]
    summary: str | None = None
    summary_generated_at: datetime | None = None


class CallReportDetailOut(CallReportOut):
    transcript: list[CallTurn]
    bookings: list[BookingDetailOut] = []


class UsageOut(BaseModel):
    minutes_used: int
    minutes_included: int

    model_config = {"from_attributes": True}


# --- Panel administratora ---


class AdminUserOut(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    role: Role
    employer_id: int | None = None
    employer_name: str | None = None
    location_count: int = 0
    created_at: datetime | None = None


class AdminUserCreate(InputModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: AssignableRole = "client"
    employer_id: DbId | None = None


class AdminUserUpdate(InputModel):
    full_name: str = Field(min_length=1, max_length=255)
    role: AssignableRole
    employer_id: DbId | None = None
    # Puste = hasło bez zmian.
    password: str | None = Field(default=None, min_length=8, max_length=128)


class AdminStatsOut(BaseModel):
    users: int
    locations: int
    resources: int
    bookings: int


# --- Sprzątanie ---


class CleaningRoomOut(BaseModel):
    room_id: int
    room_name: str
    location_id: int
    location_name: str
    location_address: str
    capacity: int
    needs_cleaning: bool
    # Gość przyjeżdża dziś - pokój do posprzątania w pierwszej kolejności.
    urgent: bool
    occupied: bool
    last_checkout: date | None = None
    next_check_in: date | None = None
    last_cleaned_at: datetime | None = None
    last_cleaned_by: str | None = None


class CleaningEntryOut(BaseModel):
    id: int
    room_id: int
    room_name: str
    location_name: str
    cleaned_at: datetime
    cleaned_by: str | None = None
    can_undo: bool


class CleaningScheduleItem(BaseModel):
    """Pobyt bez danych gościa - sprzątający widzi tylko terminy i pokoje."""

    id: int
    room_id: int
    room_name: str
    location_id: int
    location_name: str
    check_in: date
    check_out: date


class CleanerOut(BaseModel):
    """Sprzątający widziany przez pracodawcę - z zakresem budynków."""

    id: int
    email: EmailStr
    full_name: str
    all_locations: bool
    location_ids: list[int]


class DoctorAccountOut(BaseModel):
    """Konto lekarza widziane przez właściciela gabinetu."""

    id: int
    email: EmailStr
    full_name: str
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


# Lekarz ogląda dane pacjentów, stąd dłuższe hasło niż w pozostałych formularzach.
class DoctorAccountCreate(InputModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=12, max_length=128)
    # Lekarz, do którego należy konto.
    specialist_id: DbId


class DoctorLink(InputModel):
    specialist_id: DbId


class DoctorPasswordReset(InputModel):
    password: str = Field(min_length=12, max_length=128)


class CleanerLocationsUpdate(InputModel):
    all_locations: bool
    location_ids: list[DbId] = Field(default_factory=list, max_length=500)


# --- Ustawienia początku rozmowy i statystyki rozmów ---


class CallSettingsOut(BaseModel):
    call_intro: str
    default_call_intro: str
    is_default: bool
    handoff_number: str | None = None
    # Nagrywanie rozmów z konfiguratora - wtedy początek rozmowy musi o nim informować.
    record_calls: bool


class CallSettingsUpdate(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    # Pusty początek odpadł: rozmówca zawsze ma usłyszeć, że rozmawia z AI.
    call_intro: str = Field(min_length=1, max_length=500)
    handoff_number: PhoneNumber = None


# --- Kontekst asystenta (kartka z sekcjami i polami) ---

# Limit całego dokumentu: trafia w całości do promptu rozmowy głosowej, więc musi pozostać krótki.
CONTEXT_MAX_CHARS = 8000


class ContextField(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=80)
    value: str = Field(default="", max_length=300)


class ContextSection(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    # "locations" = obiekty i pokoje z bazy, "text" = dowolny tekst, "fields" = lista pól nazwa-wartość.
    kind: Literal["locations", "text", "fields"]
    title: str = Field(min_length=1, max_length=120)
    text: str = Field(default="", max_length=3000)
    items: list[ContextField] = Field(default_factory=list, max_length=20)


class ContextDocument(InputModel):
    sections: list[ContextSection] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _check_document(self):
        # Sekcja z obiektami jest obowiązkowa: to z niej asystent zna pokoje, które może rezerwować.
        if sum(section.kind == "locations" for section in self.sections) != 1:
            raise ValueError("Dokument musi zawierać dokładnie jedną sekcję z obiektami.")
        total = sum(
            len(section.title) + len(section.text) + sum(len(item.label) + len(item.value) for item in section.items)
            for section in self.sections
        )
        if total > CONTEXT_MAX_CHARS:
            raise ValueError("Dokument jest za długi.")
        return self


class ContextResourceOut(BaseModel):
    id: int
    name: str
    capacity: int
    price: float
    description: str
    is_active: bool

    model_config = {"from_attributes": True}


class ContextLocationOut(LocationOut):
    resources: list[ContextResourceOut]


class ContextOut(BaseModel):
    sections: list[ContextSection]
    is_default: bool
    max_chars: int
    # Dane z bazy pokazywane w sekcji "locations" - edytowane przez /api/locations i /api/resources.
    locations: list[ContextLocationOut]


class TopicStat(BaseModel):
    key: str
    label: str
    count: int
    example: str | None = None


class ReasonStat(BaseModel):
    key: str
    label: str
    count: int


class CallStatsOut(BaseModel):
    days: int
    total: int
    booked: int
    handoff: int
    info: int
    failed: int
    avg_duration_seconds: int
    # Liczba rozmów w każdej godzinie doby (0-23), w strefie czasowej przeglądarki.
    by_hour: list[int]
    top_topics: list[TopicStat]
    failure_reasons: list[ReasonStat]


# --- Konfigurator systemu (moduły konta, patrz app/core/modules.py) ---

MINUTES_PER_ASSISTANT = 500
MAX_ASSISTANTS = 20

ModuleKey = Literal["assistant", "knowledge", "venues", "reservations", "cleaning", "patient_cards"]
VenueType = Literal["accommodation", "restaurant", "service_point", "clinic"]


class ModuleOut(BaseModel):
    key: ModuleKey
    name: str
    description: str
    core: bool
    requires: list[ModuleKey]
    venue_types: list[VenueType]
    # Działa tylko, gdy lokale mają pokoje (noclegi bez pokoi wyłączają np. serwis sprzątający).
    requires_rooms: bool = False
    # Wybór klienta w konfiguratorze.
    chosen: bool
    # Czy moduł faktycznie działa (wybrany, zależności spełnione, pasuje do typu lokali).
    enabled: bool


class VenueTypeOut(BaseModel):
    key: VenueType
    label: str
    available: bool


class WorkspaceSettingsOut(BaseModel):
    assistant_count: int
    max_assistants: int
    minutes_per_assistant: int
    minutes_included: int
    venue_type: VenueType
    venue_types: list[VenueTypeOut]
    # Moduł rezerwacji: czy rezerwacje przyjęte przez asystenta czekają na potwierdzenie właściciela.
    require_confirmation: bool
    # Moduł asystenta: czy rozmowy są nagrywane (w gabinetach domyślnie nie).
    record_calls: bool
    # False = klient jeszcze ani razu nie zatwierdził konfiguratora - po zalogowaniu pokazujemy kreator.
    configured: bool
    # Moduł lokali (noclegi): czy lokale mają pokoje. False = rezerwuje się cały lokal.
    use_rooms: bool = True


class VenueOut(BaseModel):
    """Opis typu lokali konta - frontend dobiera według niego słownictwo i formularze."""

    type: VenueType
    unit: Literal["night", "slot"]
    resource_singular: str
    resource_plural: str
    hours_label: str
    uses_party_size: bool
    uses_services: bool
    resource_has_price: bool
    # False = noclegi bez pokoi: każdy lokal ma jeden zasób „cały lokal” (pojemność i cena lokalu).
    use_rooms: bool = True


class WorkspaceOut(BaseModel):
    modules: list[ModuleOut]
    venue: VenueOut
    # Tylko dla właściciela systemu (klient, administrator) - sprzątający widzi same moduły.
    settings: WorkspaceSettingsOut | None = None


class WorkspaceUpdate(InputModel):
    assistant_count: int = Field(ge=1, le=MAX_ASSISTANTS)
    venue_type: VenueType
    knowledge: bool
    venues: bool
    reservations: bool
    cleaning: bool
    # Tylko gabinety.
    patient_cards: bool = False
    require_confirmation: bool
    record_calls: bool
    # Tylko noclegi: False = lokale bez pokoi, rezerwacja na cały lokal. Domyślnie z pokojami.
    use_rooms: bool = True


# --- Główne informacje (całe konto) i szczegóły lokali ---

WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MAX_CLOSED_DATES = 100
INFO_TEXT_MAX = 3000


class TimeRange(InputModel):
    open: time
    close: time

    @model_validator(mode="after")
    def _check_order(self):
        # Bez przedziałów przez północ - lokal czynny po północy wpisuje dwa przedziały w kolejnych dniach.
        if self.close <= self.open:
            raise ValueError("Godzina zamknięcia musi być późniejsza niż godzina otwarcia.")
        return self


class OpeningHours(InputModel):
    """Godziny otwarcia w tygodniu: dla każdego dnia do trzech przedziałów; pusta lista = nieczynne."""

    mon: list[TimeRange] = Field(default_factory=list, max_length=3)
    tue: list[TimeRange] = Field(default_factory=list, max_length=3)
    wed: list[TimeRange] = Field(default_factory=list, max_length=3)
    thu: list[TimeRange] = Field(default_factory=list, max_length=3)
    fri: list[TimeRange] = Field(default_factory=list, max_length=3)
    sat: list[TimeRange] = Field(default_factory=list, max_length=3)
    sun: list[TimeRange] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def _check_overlaps(self):
        for key in WEEKDAY_KEYS:
            ranges = sorted(getattr(self, key), key=lambda r: r.open)
            if any(prev.close > nxt.open for prev, nxt in zip(ranges, ranges[1:])):
                raise ValueError("Przedziały godzin w jednym dniu nie mogą się nakładać.")
            setattr(self, key, ranges)
        return self


# --- Specjaliści (gabinety) ---


class SpecialistPlacementWrite(InputModel):
    location_id: DbId
    # None = godziny jak w lokalizacji (tylko dla osoby przyjmującej w jednym miejscu).
    working_hours: OpeningHours | None = None


class SpecialistWrite(InputModel):
    name: str = Field(min_length=1, max_length=255)
    description: str = Field(default="", max_length=500)
    placements: list[SpecialistPlacementWrite] = Field(min_length=1, max_length=50)


class SpecialistPlacementOut(BaseModel):
    resource_id: int
    location_id: int
    location_name: str
    is_active: bool
    working_hours: OpeningHours | None = None


class SpecialistOut(BaseModel):
    id: int
    name: str
    description: str
    placements: list[SpecialistPlacementOut]


class DoctorOut(BaseModel):
    """Lekarz gabinetu. Brak `account` - nie może się logować, brak `specialist` - konto bez przypisanego lekarza."""

    specialist: SpecialistOut | None = None
    account: DoctorAccountOut | None = None


class BusinessProfile(InputModel):
    """Główne informacje o firmie - wspólne dla wszystkich lokali konta i dla asystentów."""

    model_config = ConfigDict(str_strip_whitespace=True)

    display_name: str = Field(default="", max_length=120)
    phone: PhoneNumber = None
    email: EmailStr | None = None
    website: str = Field(default="", max_length=200, pattern=r"^(https?://\S+)?$")
    opening_hours: OpeningHours = Field(default_factory=OpeningHours)
    closed_dates: list[date] = Field(default_factory=list, max_length=MAX_CLOSED_DATES)
    general_info: str = Field(default="", max_length=INFO_TEXT_MAX)
    # Typy z rezerwacją na godziny (restauracje): domyślna długość rezerwacji w minutach.
    booking_minutes: int = Field(default=120, ge=15, le=480)


class LocationDetails(InputModel):
    """Szczegóły jednego lokalu - uzupełniają albo nadpisują główne informacje."""

    model_config = ConfigDict(str_strip_whitespace=True)

    phone: PhoneNumber = None
    # None = godziny otwarcia z głównych informacji.
    opening_hours: OpeningHours | None = None
    # Dni zamknięte tylko tego lokalu (dodatkowo do dni z głównych informacji).
    closed_dates: list[date] = Field(default_factory=list, max_length=MAX_CLOSED_DATES)
    extra_info: str = Field(default="", max_length=INFO_TEXT_MAX)
    # None = długość z głównych informacji.
    booking_minutes: int | None = Field(default=None, ge=15, le=480)


class BusinessProfileOut(BaseModel):
    profile: BusinessProfile
    venue_type: VenueType
    # "night" | "slot" - od tego zależy, czy formularz pokazuje długość rezerwacji.
    booking_unit: str
    hours_label: str


class LocationDetailsOut(BaseModel):
    location_id: int
    location_name: str
    details: LocationDetails
    # Wartości z głównych informacji, pokazywane jako domyślne, gdy lokal ich nie nadpisuje.
    default_opening_hours: OpeningHours
    default_booking_minutes: int
    booking_unit: str
    hours_label: str


# --- Karta pacjenta (gabinety) ---


class PatientData(BaseModel):
    """Dane pacjenta na karcie. Bez ścisłej walidacji, bo startowe wartości pochodzą z rezerwacji."""

    full_name: str = ""
    pesel: str = ""
    birth_date: date | None = None
    phone: str | None = None
    email: str | None = None
    address: str = ""
    visit_reason: str = ""
    conditions: str = ""
    medications: str = ""
    allergies: str = ""
    notes: str = ""


class PatientCardWrite(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str = Field(min_length=1, max_length=255)
    pesel: str = Field(default="", pattern=r"^([0-9]{11})?$")
    birth_date: date | None = Field(default=None, ge=date(1900, 1, 1))
    phone: PhoneNumber = None
    email: EmailStr | None = None
    address: str = Field(default="", max_length=300)
    visit_reason: str = Field(default="", max_length=1000)
    conditions: str = Field(default="", max_length=1000)
    medications: str = Field(default="", max_length=1000)
    allergies: str = Field(default="", max_length=1000)
    notes: str = Field(default="", max_length=3000)

    @model_validator(mode="after")
    def _check_birth_date(self):
        if self.birth_date and self.birth_date > date.today():
            raise ValueError("Data urodzenia nie może być w przyszłości.")
        return self


class PatientVisitOut(BaseModel):
    start_at: datetime
    end_at: datetime
    service: str | None
    specialist: str
    location: str
    status: str


class PatientCardOut(BaseModel):
    booking_id: int
    call_id: int
    call_started_at: datetime
    clinic_name: str
    clinic_contact: str
    visit: PatientVisitOut
    patient: PatientData
    # None = karta jeszcze niezapisana, pokazuje dane z rezerwacji.
    updated_at: datetime | None = None


# --- Usługi lokalu (punkty usługowe, gabinety) ---


class OfferingWrite(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    duration_minutes: int = Field(ge=5, le=480)
    price: float = Field(default=0, ge=0, le=1_000_000)
    is_active: bool = True
    # Kto wykonuje usługę; pusta lista = każdy aktywny zasób lokalu.
    resource_ids: list[DbId] = Field(default_factory=list, max_length=100)


class OfferingOut(BaseModel):
    id: int
    location_id: int
    name: str
    description: str
    duration_minutes: int
    price: float
    is_active: bool
    resource_ids: list[int]


# --- Wolne terminy (rezerwacje na godziny) ---


class FreeSlotOut(BaseModel):
    resource_id: int
    resource_name: str
    location_id: int
    location_name: str
    start_at: datetime
    end_at: datetime


# --- Środowisko pokazowe (osobne tabele demo_*, API /api/demo i /api/admin/demo-accounts) ---

DEMO_MAX_BOOKINGS = 300
DEMO_MAX_NIGHTS = 60


class DemoAccountOut(BaseModel):
    """Konto pokazowe zalogowane w przeglądarce - rola "demo" przełącza frontend na środowisko pokazowe."""

    id: int
    email: EmailStr
    full_name: str
    role: Literal["demo"] = "demo"
    expires_at: datetime
    # False = pierwsze logowanie - frontend prowadzi przez konfigurację (asystent, lokal).
    configured: bool = False


class DemoAccountAdminOut(BaseModel):
    id: int
    email: EmailStr
    label: str
    created_at: datetime
    expires_at: datetime
    created_by: str | None = None


class DemoAccountCreate(InputModel):
    email: EmailStr
    label: str = Field(default="", max_length=120)
    # Hasło generuje przeglądarka administratora (widzi je przed zapisem i sam przekazuje klientowi);
    # backend zapisuje wyłącznie skrót i nigdy go nie zwraca.
    password: str = Field(min_length=12, max_length=128)


class DemoAssistantOut(BaseModel):
    name: str
    voice: str
    greeting: str
    traits: str

    model_config = {"from_attributes": True}


class DemoAssistantUpdate(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=255)
    # Bez pola głosu: w wersji pokazowej dostępny jest tylko jeden głos (DEMO_VOICE w app/core/demo.py).
    # Całe powitanie - nie może być puste, bo rozmówca zawsze ma usłyszeć, że rozmawia z AI.
    greeting: str = Field(min_length=1, max_length=500)
    traits: str = Field(default="", max_length=2000)


class DemoLocationOut(BaseModel):
    """Lokal konta pokazowego - rezerwowany w całości (bez pokoi)."""

    name: str
    address: str
    description: str
    latitude: float
    longitude: float
    capacity: int
    price: float

    model_config = {"from_attributes": True}


class DemoLocationUpdate(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=255)
    address: str = Field(default="", max_length=255)
    # Opcjonalny.
    description: str = Field(default="", max_length=500)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    capacity: int = Field(ge=1, le=50)
    price: float = Field(ge=0, le=1_000_000)


class DemoBookingOut(BaseModel):
    id: int
    guest_name: str
    check_in: date
    check_out: date
    # True = przyjęta przez asystenta w rozmowie testowej.
    from_call: bool = False


class DemoBookingWrite(InputModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    guest_name: str = Field(min_length=1, max_length=255)
    check_in: date
    check_out: date


# --- Administrator systemu (/api/system) ---


class SystemOverviewOut(BaseModel):
    clients: int
    administrators: int
    room_cleaners: int
    doctors: int
    configured_accounts: int
    demo_accounts: int
    minutes_used: int
    minutes_included: int
    calls_total: int
    calls_last_30_days: int
    bookings_total: int


class SystemUserOut(BaseModel):
    id: int
    email: EmailStr
    full_name: str
    role: Role
    created_at: datetime | None = None
    # Tylko konta zarządzające obiektami (klient, administrator) mają własny system.
    venue_type: VenueType | None = None
    configured: bool = False
    assistants: int = 0
    active_assistants: int = 0
    locations: int = 0
    bookings: int = 0
    calls: int = 0
    last_call_at: datetime | None = None
    minutes_used: int = 0
    minutes_included: int = 0


class DemoAccountPreviewOut(BaseModel):
    account: DemoAccountAdminOut
    assistant: DemoAssistantOut | None = None
    location: DemoLocationOut | None = None
    bookings: list[DemoBookingOut] = []


# --- Test rozmowy i historia rozmów w wersji pokazowej ---

# Każda rozmowa testowa to wywołania Gemini i Fish Audio na koszt systemu - limit na konto pokazowe.
DEMO_MAX_CALLS = 50


class DemoTestInfoOut(BaseModel):
    # Wstęp (informacja o asystencie i nagrywaniu) - rozmówca nie może go przerwać.
    intro: str
    greeting: str
    remaining_calls: int


class DemoTestChatIn(InputModel):
    # None = pierwsza wiadomość rozmowy - serwer zakłada wtedy nową rozmowę w historii.
    call_id: DbId | None = None
    messages: list[TestMessage] = Field(min_length=1, max_length=60)


class DemoTestChatOut(TestChatOut):
    call_id: int


class DemoCallOut(BaseModel):
    id: int
    started_at: datetime
    ended_at: datetime
    duration_seconds: int
    outcome: str
    user_turns: int
    transcript: list[CallTurn]


class DemoCallStatsOut(BaseModel):
    total: int
    last_7_days: int
    booked: int
    handoff: int
    info: int
    average_duration_seconds: int
    last_call_at: datetime | None = None
    remaining: int
