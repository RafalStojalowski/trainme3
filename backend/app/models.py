import datetime

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    or_,
    select,
    type_coerce,
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, aliased, mapped_column, relationship

from app.database import Base


class Greeting(Base):
    __tablename__ = "greetings"

    id: Mapped[int] = mapped_column(primary_key=True)
    text: Mapped[str] = mapped_column(String(255), nullable=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False, server_default="")
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    # "administrator" | "client" | "room_cleaner" | "doctor" | "system_admin" - patrz app/core/roles.py
    role: Mapped[str] = mapped_column(String(20), nullable=False, server_default="client")
    # Tylko dla room_cleaner i doctor: konto (klient lub administrator), dla którego pracuje.
    employer_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Tylko dla room_cleaner: True = wszystkie budynki pracodawcy (także dodane później),
    # False = tylko te z tabeli cleaner_locations.
    cleans_all_locations: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="1")
    # Wspólny początek każdej rozmowy asystentów konta (informacja o AI i nagrywaniu).
    # NULL = tekst domyślny (DEFAULT_CALL_INTRO w app/core/voice/prompt.py).
    call_intro: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Numer, na który asystent przekierowuje rozmowę do człowieka (E.164). NULL = brak przekierowania.
    handoff_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # JSON: dokument kontekstu asystentów konta (sekcje i pola, patrz ContextDocument w schemas.py).
    # NULL = dokument domyślny (DEFAULT_CONTEXT w app/core/voice/context.py).
    assistant_context: Mapped[str | None] = mapped_column(Text, nullable=True)

    sessions: Mapped[list["Session"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    assistants: Mapped[list["Assistant"]] = relationship(cascade="all, delete-orphan")
    locations: Mapped[list["Location"]] = relationship(cascade="all, delete-orphan")


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    # SHA-256 skrótu tokena z ciasteczka - surowy token nigdy nie trafia do bazy,
    # więc wyciek bazy nie pozwala od razu przejąć aktywnych sesji.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)

    user: Mapped["User"] = relationship(back_populates="sessions")


class Location(Base):
    __tablename__ = "locations"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False, server_default="")
    description: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    # domyślnie środek Warszawy - realne współrzędne nadpisywane przy seedowaniu/edycji
    latitude: Mapped[float] = mapped_column(Float, nullable=False, server_default="52.2297")
    longitude: Mapped[float] = mapped_column(Float, nullable=False, server_default="21.0122")
    # JSON: szczegóły lokalu (schemat LocationDetails w schemas.py). NULL = brak szczegółów.
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Typ lokalu (app/core/venue_types.py). Konto widzi tylko lokale swojego aktualnego typu - po zmianie typu
    # w konfiguratorze pozostałe są ukryte, nie usunięte.
    venue_type: Mapped[str] = mapped_column(String(20), nullable=False, server_default="accommodation")

    resources: Mapped[list["Resource"]] = relationship(cascade="all, delete-orphan", order_by="Resource.id")
    offerings: Mapped[list["Offering"]] = relationship(cascade="all, delete-orphan", order_by="Offering.id")


offering_resources = Table(
    "offering_resources",
    Base.metadata,
    Column("offering_id", ForeignKey("offerings.id", ondelete="CASCADE"), primary_key=True),
    Column("resource_id", ForeignKey("resources.id", ondelete="CASCADE"), primary_key=True),
)


class Offering(Base):
    """Usługa lokalu (punkty usługowe, gabinety): czas trwania i cena. Wprowadzana na stronie szczegółów lokalu."""

    __tablename__ = "offerings"

    id: Mapped[int] = mapped_column(primary_key=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="1")

    # Kto wykonuje usługę. Pusta lista = każdy aktywny zasób lokalu.
    resources: Mapped[list["Resource"]] = relationship(secondary=offering_resources, order_by="Resource.id")


class Specialist(Base):
    """Osoba przyjmująca w gabinetach konta. Przypisania do lokalizacji to jej zasoby (Resource.specialist_id)."""

    __tablename__ = "specialists"
    __table_args__ = (Index("uq_specialists_account_id", "account_id", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    # Konto lekarza (users.role = doctor), którym ta osoba się loguje. W bazie nie ma klucza obcego, więc przy usuwaniu
    # konta lub zmianie roli trzeba wywołać unlink_account (app/core/specialists.py).
    account_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class Resource(Base):
    """To, co się rezerwuje: pokój, stolik, stanowisko albo specjalista - zależnie od typu lokali konta
    (app/core/venue_types.py)."""

    __tablename__ = "resources"
    __table_args__ = (Index("uq_resources_specialist_location", "specialist_id", "location_id", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("locations.id", ondelete="CASCADE"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Liczba osób (pokój, stolik); dla stanowisk i specjalistów zwykle 1.
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="2")
    # Cena za jednostkę rezerwacji (noclegi: za noc). Typy bez ceny przy zasobie mają 0.
    price: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    # Opis widoczny dla asystenta (noclegi: udogodnienia).
    description: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    # False = zasób widoczny dla właściciela, ale niedostępny dla asystentów głosowych i sprzątających.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="1")
    # Tylko noclegi: ręczne "do posprzątania" ustawione przez właściciela - obowiązuje do następnego
    # wpisu w room_cleanings.
    manual_dirty_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    # Tylko noclegi: zasób „cały lokal” - rezerwacja na cały obiekt, gdy konto działa bez pokoi
    # (konfigurator, moduł „Lokale”). Każdy lokal noclegowy ma co najwyżej jeden taki zasób.
    is_whole_location: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="0")
    # Tylko gabinety: osoba, do której należy zasób. Ta sama osoba w kilku lokalizacjach to kilka zasobów.
    specialist_id: Mapped[int | None] = mapped_column(ForeignKey("specialists.id"), nullable=True)
    # Tylko gabinety, JSON (schemat OpeningHours): godziny pracy osoby w tej lokalizacji. NULL = jak w lokalizacji.
    working_hours: Mapped[str | None] = mapped_column(Text, nullable=True)

    bookings: Mapped[list["Booking"]] = relationship(cascade="all, delete-orphan", order_by="Booking.start_at")


class Booking(Base):
    """Rezerwacja zasobu na przedział czasu. Noclegi: od dnia przyjazdu 15:00 do dnia wyjazdu 11:00
    (patrz stay_bounds w app/core/venue_types.py)."""

    __tablename__ = "bookings"
    __table_args__ = (Index("ix_bookings_resource_start", "resource_id", "start_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("resources.id", ondelete="CASCADE"), nullable=False)
    guest_name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Czas lokalny bez strefy.
    start_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    end_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    # Liczba osób (stolik); NULL, gdy typ lokali jej nie wymaga.
    party_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Zarezerwowana usługa (punkty usługowe, gabinety); NULL w pozostałych typach.
    offering_id: Mapped[int | None] = mapped_column(ForeignKey("offerings.id", ondelete="SET NULL"), nullable=True)
    # NULL = rezerwacja wprowadzona ręcznie, bez udziału wirtualnego asystenta.
    assistant_id: Mapped[int | None] = mapped_column(
        ForeignKey("assistants.id", ondelete="SET NULL"), nullable=True
    )
    guest_phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # "pending" = przyjęta przez asystenta w rozmowie, czeka na potwierdzenie właściciela
    # (termin jest już zablokowany); "confirmed" = potwierdzona lub wprowadzona ręcznie.
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="confirmed")
    # Rozmowa, w której powstała rezerwacja (NULL dla rezerwacji ręcznych).
    call_id: Mapped[int | None] = mapped_column(
        ForeignKey("calls.id", ondelete="SET NULL"), index=True, nullable=True
    )

    # Daty pobytu (noclegi) - dzień rozpoczęcia i zakończenia rezerwacji. Działają też w zapytaniach SQL.
    @hybrid_property
    def check_in(self) -> datetime.date:
        return self.start_at.date()

    @check_in.inplace.expression
    @classmethod
    def _check_in_expression(cls):
        return type_coerce(func.date(cls.start_at), Date)

    @hybrid_property
    def check_out(self) -> datetime.date:
        return self.end_at.date()

    @check_out.inplace.expression
    @classmethod
    def _check_out_expression(cls):
        return type_coerce(func.date(cls.end_at), Date)

    @classmethod
    def overlapping(cls, resource_id, start_at: datetime.datetime, end_at: datetime.datetime):
        """Zapytanie o rezerwacje zasobu nakładające się na podany przedział (jeden warunek dla wszystkich typów).

        Rezerwacja „całego lokalu” koliduje z każdą rezerwacją pokoju w tym lokalu i odwrotnie - dzięki temu
        przełączenie konta między trybem z pokojami i bez nich nigdy nie dopuści do podwójnej rezerwacji.
        Tak samo kolidują ze sobą wizyty tego samego specjalisty w różnych lokalizacjach.
        resource_id może być liczbą albo kolumną zapytania zewnętrznego (np. Resource.id)."""
        booked = aliased(Resource)
        target = aliased(Resource)
        same_location_whole = (
            select(target.id)
            .where(
                target.id == resource_id,
                target.location_id == booked.location_id,
                or_(target.is_whole_location.is_(True), booked.is_whole_location.is_(True)),
            )
            # resource_id bywa kolumną zapytania zewnętrznego - korelujemy wszystko poza własnym aliasem.
            .correlate_except(target)
            .exists()
        )
        person = aliased(Resource)
        same_specialist = (
            select(person.id)
            # specialist_id NULL nigdy nie jest równe NULL, więc zwykłych zasobów ten warunek nie łączy.
            .where(person.id == resource_id, person.specialist_id == booked.specialist_id)
            .correlate_except(person)
            .exists()
        )
        return (
            select(cls.id)
            .join(booked, cls.resource_id == booked.id)
            .where(
                cls.start_at < end_at,
                cls.end_at > start_at,
                or_(cls.resource_id == resource_id, same_location_whole, same_specialist),
            )
        )


class RoomCleaning(Base):
    """Wpis w dzienniku sprzątania (moduł tylko dla noclegów) - jeden wiersz na każde oznaczenie pokoju
    jako posprzątanego. room_id wskazuje zasób (resources.id)."""

    __tablename__ = "room_cleanings"

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("resources.id", ondelete="CASCADE"), index=True, nullable=False)
    cleaned_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    cleaned_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc), nullable=False
    )


cleaner_locations = Table(
    "cleaner_locations",
    Base.metadata,
    Column("cleaner_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("location_id", ForeignKey("locations.id", ondelete="CASCADE"), primary_key=True),
)


class Assistant(Base):
    __tablename__ = "assistants"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # "active" | "offline" - włącza i wyłącza odbieranie połączeń (trwające rozmowy: /api/calls/live)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    # Zawsze „Wojciech” - identyfikator głosu w Fish Audio bierzemy z settings.assistant_voice_id (voice_id nieużywane).
    voice: Mapped[str] = mapped_column(String(255), nullable=False)
    voice_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # Nieużywane w panelu: powitanie ustawia się tylko w users.call_intro. Starsza treść jest dołączana do niego
    # (core/voice/prompt.py: call_intro_for) i czyszczona przy zapisie początku rozmowy.
    greeting: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    # Numer w formacie E.164, pod którym asystent odbiera połączenia.
    phone_number: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    traits: Mapped[str] = mapped_column(String(2000), nullable=False)
    minutes_used: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )

    # Asystent nie jest przypisany do budynków - obsługuje wszystkie obiekty swojego właściciela.
    # Relacja tylko do odczytu, żeby reszta kodu (prompt, rezerwacje) mogła z niej korzystać.
    locations: Mapped[list["Location"]] = relationship(
        "Location",
        primaryjoin="Assistant.user_id == foreign(Location.user_id)",
        viewonly=True,
        order_by="Location.id",
    )


class Call(Base):
    __tablename__ = "calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    assistant_id: Mapped[int | None] = mapped_column(
        ForeignKey("assistants.id", ondelete="SET NULL"), nullable=True
    )
    # Nazwa pokoju LiveKit - jedno połączenie to jeden pokój.
    room_name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    caller_number: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # "in_progress" | "completed"
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    started_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    ended_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    # JSON: lista {"role": "user" | "assistant", "text": "..."}
    transcript: Mapped[str] = mapped_column(Text, nullable=False, server_default="[]")
    # Nazwa pliku z nagraniem w katalogu backend/recordings (NULL = brak nagrania).
    recording_file: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Wynik rozmowy: "booked" | "handoff" | "info" | "failed" (NULL = ustalany z transkrypcji, patrz call_stats).
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Dla outcome="failed": no_availability | not_completed | booking_error | no_speech |
    # assistant_offline | limit_exceeded
    failure_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)


class CallReport(Base):
    """Podsumowanie rozmowy przygotowane przez Gemini (strona „Raporty”, app/core/call_reports.py)."""

    __tablename__ = "call_reports"
    __table_args__ = (UniqueConstraint("call_id", name="uq_call_reports_call"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    call_id: Mapped[int] = mapped_column(ForeignKey("calls.id", ondelete="CASCADE"), nullable=False)
    # "pending" (czeka) | "processing" (w trakcie) | "ready" | "failed"
    status: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Kiedy proces API podjął zlecenie - po przerwanym procesie można je podjąć ponownie.
    claimed_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)
    generated_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)


class PatientCard(Base):
    """Dane pacjenta uzupełnione do wizyty umówionej przez asystenta (gabinety, app/core/patient_cards.py)."""

    __tablename__ = "patient_cards"
    __table_args__ = (UniqueConstraint("booking_id", name="uq_patient_cards_booking"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[int] = mapped_column(ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False)
    # JSON walidowany schematem PatientCardWrite (schemas.py).
    data: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)


class AccountModule(Base):
    """Wybór klienta w konfiguratorze: czy dany moduł jest włączony i z jakimi ustawieniami (app/core/modules.py)."""

    __tablename__ = "account_modules"
    __table_args__ = (UniqueConstraint("user_id", "module_key", name="uq_account_modules_user_module"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    module_key: Mapped[str] = mapped_column(String(40), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="1")
    # JSON walidowany schematem modułu (np. AssistantModuleConfig). NULL = ustawienia domyślne.
    config: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.datetime.now(datetime.timezone.utc),
        onupdate=lambda: datetime.datetime.now(datetime.timezone.utc),
    )


class BusinessProfile(Base):
    """Główne informacje o firmie klienta - wspólne dla wszystkich jego lokali (strona „Główne informacje”)."""

    __tablename__ = "business_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    # JSON walidowany schematem BusinessProfile (schemas.py).
    data: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.datetime.now(datetime.timezone.utc),
        onupdate=lambda: datetime.datetime.now(datetime.timezone.utc),
    )


class ClientUsage(Base):
    __tablename__ = "client_usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    minutes_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    minutes_included: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


# --- Środowisko pokazowe (konta demo) ---
# Celowo osobne tabele: konta pokazowe nie mają dostępu do danych systemu, a system nie widzi ich danych.
# Konto żyje tydzień (DemoAccount.expires_at); po wygaśnięciu jest usuwane razem z danymi (app/core/demo.py).


class DemoAccount(Base):
    __tablename__ = "demo_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    # Opis dla administratora i nazwa wyświetlana w środowisku pokazowym (np. firma, dla której jest pokaz).
    label: Mapped[str] = mapped_column(String(120), nullable=False, server_default="")
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc), nullable=False
    )
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    # Kiedy klient zakończył konfigurację po pierwszym logowaniu. NULL = przy logowaniu pokazujemy kreator.
    configured_at: Mapped[datetime.datetime | None] = mapped_column(DateTime, nullable=True)

    sessions: Mapped[list["DemoSession"]] = relationship(cascade="all, delete-orphan")
    calls: Mapped[list["DemoCall"]] = relationship(cascade="all, delete-orphan")
    assistant: Mapped["DemoAssistant | None"] = relationship(cascade="all, delete-orphan", uselist=False)
    location: Mapped["DemoLocation | None"] = relationship(cascade="all, delete-orphan", uselist=False)


class DemoSession(Base):
    __tablename__ = "demo_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    # SHA-256 tokena z ciasteczka - jak w sessions; ciasteczko to samo, ale tokeny demo nie istnieją w sessions.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    account_id: Mapped[int] = mapped_column(ForeignKey("demo_accounts.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime, default=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    expires_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)

    account: Mapped["DemoAccount"] = relationship(back_populates="sessions")


class DemoAssistant(Base):
    """Jedyny asystent konta pokazowego - sama konfiguracja, bez telefonu i rozmów."""

    __tablename__ = "demo_assistants"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("demo_accounts.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    voice: Mapped[str] = mapped_column(String(255), nullable=False)
    # Całe powitanie konta demo (w systemie: users.call_intro).
    greeting: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    traits: Mapped[str] = mapped_column(String(2000), nullable=False, server_default="")


class DemoLocation(Base):
    """Jedyny lokal konta pokazowego - to on jest rezerwowany (w wersji pokazowej nie ma pokoi)."""

    __tablename__ = "demo_locations"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("demo_accounts.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(String(255), nullable=False, server_default="")
    description: Mapped[str] = mapped_column(String(500), nullable=False, server_default="")
    # Położenie na mapie - ustawiane wyszukiwarką adresu albo pinezką (jak w systemie). Domyślnie środek Warszawy.
    latitude: Mapped[float] = mapped_column(Float, nullable=False, server_default="52.2297")
    longitude: Mapped[float] = mapped_column(Float, nullable=False, server_default="21.0122")
    # Ile osób mieści lokal i ile kosztuje noc - asystent podaje cenę pobytu i odrzuca za duże grupy.
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, server_default="4")
    price: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")

    bookings: Mapped[list["DemoBooking"]] = relationship(cascade="all, delete-orphan")


class DemoBooking(Base):
    """Rezerwacja całego lokalu na pobyt - w danym terminie lokal ma najwyżej jedną rezerwację."""

    __tablename__ = "demo_bookings"

    id: Mapped[int] = mapped_column(primary_key=True)
    location_id: Mapped[int] = mapped_column(
        ForeignKey("demo_locations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    guest_name: Mapped[str] = mapped_column(String(255), nullable=False)
    check_in: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    check_out: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    # Rozmowa testowa, w której asystent przyjął rezerwację (NULL = dodana ręcznie w kalendarzu).
    call_id: Mapped[int | None] = mapped_column(
        ForeignKey("demo_calls.id", ondelete="SET NULL"), index=True, nullable=True
    )


class DemoCall(Base):
    """Rozmowa testowa z asystentem w wersji pokazowej (przeglądarka zamiast telefonu).

    Serwer zapisuje ją sam przy każdej wymianie zdań - historia i statystyki nie zależą od tego,
    czy klient kliknie „zakończ”."""

    __tablename__ = "demo_calls"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("demo_accounts.id", ondelete="CASCADE"), index=True, nullable=False
    )
    started_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    ended_at: Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)
    # JSON: lista {"role": "user" | "assistant", "text": "..."}
    transcript: Mapped[str] = mapped_column(Text, nullable=False, server_default="[]")
    # "booked" | "handoff" | "info" - jak w rozmowach systemu (rezerwacje w teście są symulowane).
    outcome: Mapped[str] = mapped_column(String(20), nullable=False, server_default="info")
    # Asystent zakończył rozmowę narzędziem end_call - kolejne wiadomości w tej rozmowie są odrzucane.
    ended: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="0")
