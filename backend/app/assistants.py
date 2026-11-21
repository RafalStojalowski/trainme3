from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_manager
from app.business import load_profile
from app.database import get_db
from app.models import Assistant, Booking, ClientUsage, Location, Offering, Resource, RoomCleaning, User
from app.modules import (
    CLEANING,
    RESERVATIONS,
    VENUES,
    WHOLE_LOCATION_NAME,
    ensure_whole_location_resources,
    load_workspace,
    mode_resources,
    require_module,
    resource_mode_condition,
    visible_location_conditions,
    workspace_for,
)
from app.room_state import room_blocked_for_stay, rooms_needing_cleaning
from app.schemas import (
    MAX_DB_ID,
    AssistantOut,
    AssistantUpdate,
    LocationCreate,
    LocationDetailOut,
    LocationOut,
    BookingDetailOut,
    BookingOut,
    BookingWrite,
    FreeSlotOut,
    NightBookingWrite,
    PathId,
    ResourceActiveUpdate,
    ResourceCreate,
    ResourceOption,
    ResourceOut,
    RoomCleaningStateUpdate,
    SlotBookingWrite,
    UsageOut,
)
from app.slots import (
    MAX_DAYS_AHEAD,
    SlotError,
    free_slots_for_day,
    insert_slot_booking,
    resolve_slot_request,
)
from app.venue_types import VENUE_TYPES_BY_KEY, stay_bounds
from app.voice.telephony import sync_phone_numbers

router =APIRouter(prefix="/api", tags=["assistants"])

ROOM_TEMPLATE = [
    ("Pokój Standard", 2, 250.0, "Wi-Fi, TV, prywatna łazienka"),
    ("Pokój Comfort", 2, 320.0, "Wi-Fi, TV, klimatyzacja, minibar"),
    ("Apartament Rodzinny", 4, 480.0, "Wi-Fi, TV, aneks kuchenny, pralka"),
    ("Studio", 1, 190.0, "Wi-Fi, TV, aneks kuchenny"),
]

GUEST_NAMES = [
    "Marta Kowalska", "Piotr Zieliński", "Anna Nowak", "Tomasz Wiśniewski",
    "Katarzyna Lewandowska", "Michał Wójcik", "Agnieszka Kamińska", "Paweł Dąbrowski",
    "Magdalena Zając", "Krzysztof Szymański",
]

# (check_in_offset, check_out_offset) w dniach względem dzisiejszej daty - zróżnicowane,
# żeby na liście rezerwacji było widać zarówno zakończone, trwające, jak i nadchodzące pobyty.
RESERVATION_OFFSET_POOL = [
    (-18, -14),
    (-6, -3),
    (-1, 2),
    (4, 7),
    (12, 16),
    (25, 30),
]


def _ensure_demo_data(db: DbSession, user: User) -> None:
    if db.scalar(select(ClientUsage).where(ClientUsage.user_id == user.id)):
        return

    apartament = Location(
        user_id=user.id,
        name="Apartament Stare Miasto",
        address="ul. Floriańska 15, Kraków",
        description="Klimatyczny apartament w sercu krakowskiego Starego Miasta, blisko Rynku Głównego.",
        latitude=50.0614,
        longitude=19.9372,
    )
    dom = Location(
        user_id=user.id,
        name="Dom nad Jeziorem",
        address="Giżycko, Mazury",
        description="Przestronny dom z prywatnym pomostem, idealny na wypoczynek nad wodą.",
        latitude=54.0288,
        longitude=21.7666,
    )
    loft = Location(
        user_id=user.id,
        name="Loft Praga",
        address="ul. Ząbkowska 20, Warszawa",
        description="Industrialny loft na warszawskiej Pradze, w pobliżu klimatycznych knajpek i galerii.",
        latitude=52.2515,
        longitude=21.0364,
    )
    extra_locations = [
        Location(user_id=user.id, name=name, address=address, description=f"{name} - komfortowy obiekt na wynajem w atrakcyjnej lokalizacji.", latitude=lat, longitude=lng)
        for name, address, lat, lng in [
            ("Apartament Rynek", "Rynek 5, Wrocław", 51.1079, 17.0385),
            ("Rezydencja Długi Targ", "ul. Długi Targ 10, Gdańsk", 54.3520, 18.6466),
            ("Loft Stary Rynek", "Stary Rynek 8, Poznań", 52.4064, 16.9252),
            ("Górska Chata", "ul. Krupówki 22, Zakopane", 49.2992, 19.9496),
            ("Apartament nad Morzem", "ul. Monte Cassino 12, Sopot", 54.4418, 18.5601),
            ("Domek w Górach", "Wisła, Beskidy", 49.6423, 18.8514),
            ("Kamienica Staromiejska", "Rynek Staromiejski 3, Toruń", 53.0138, 18.5981),
        ]
    ]
    all_locations = [apartament, dom, loft, *extra_locations]
    db.add_all(all_locations)
    db.flush()

    assistant = Assistant(
        user_id=user.id,
        name=ASSISTANT_NAME,
        status="active",
        voice=ASSISTANT_VOICE,
        traits="Uprzejmy i rzeczowy, podaje fakty o cenach i dostępności, nie narzuca dodatkowych usług. "
        "Nie negocjuje cen — kieruje takie pytania do właściciela.",
        minutes_used=742,
    )
    db.add(assistant)
    db.flush()

    # Demo rezerwacje: część przyjęta przez asystenta, część ręczna - żeby strona
    # rezerwacji miała sporo zróżnicowanych danych do przeglądania i filtrowania.
    assistant_cycle = [assistant.id, assistant.id, None]

    today = date.today()
    reservation_index = 0
    for location in all_locations:
        rooms = [
            Resource(location_id=location.id, name=name, capacity=capacity, price=price, description=amenities)
            for name, capacity, price, amenities in ROOM_TEMPLATE
        ]
        db.add_all(rooms)
        db.flush()

        for room in rooms[:2]:
            check_in_offset, check_out_offset = RESERVATION_OFFSET_POOL[reservation_index % len(RESERVATION_OFFSET_POOL)]
            start_at, end_at = stay_bounds(
                today + timedelta(days=check_in_offset), today + timedelta(days=check_out_offset)
            )
            db.add(
                Booking(
                    resource_id=room.id,
                    guest_name=GUEST_NAMES[reservation_index % len(GUEST_NAMES)],
                    start_at=start_at,
                    end_at=end_at,
                    assistant_id=assistant_cycle[reservation_index % len(assistant_cycle)],
                )
            )
            reservation_index += 1

    db.add(ClientUsage(user_id=user.id, minutes_used=742, minutes_included=1500))
    db.commit()


def _get_owned_location(db: DbSession, user: User, location_id: int) -> Location:
    location = db.scalar(
        select(Location).where(Location.id == location_id, *visible_location_conditions(db, user))
    )
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")
    return location


def _get_owned_resource(db: DbSession, user: User, resource_id: int) -> Resource:
    resource = db.scalar(
        select(Resource).join(Location, Resource.location_id == Location.id).where(
            Resource.id == resource_id,
            *visible_location_conditions(db, user),
            # Pokoje są ukryte w trybie „cały lokal” i odwrotnie.
            resource_mode_condition(workspace_for(db, user)),
        )
    )
    if not resource:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found")
    return resource


# Asystent jest jeden na konto: liczba asystentów z konfiguratora przekłada się tylko na pulę minut.
ASSISTANT_NAME = "Wirtualny asystent"
# Jedyny dostępny głos (identyfikator w Fish Audio: settings.assistant_voice_id).
ASSISTANT_VOICE = "Wojciech"


def account_assistant(db: DbSession, user: User) -> Assistant:
    """Asystent konta - tworzony przy pierwszym użyciu, jeśli jeszcze go nie ma."""
    _ensure_demo_data(db, user)
    assistant = db.scalar(select(Assistant).where(Assistant.user_id == user.id).order_by(Assistant.id).limit(1))
    if assistant:
        return assistant
    assistant = Assistant(user_id=user.id, name=ASSISTANT_NAME, status="offline", voice=ASSISTANT_VOICE, traits="")
    db.add(assistant)
    db.commit()
    db.refresh(assistant)
    return assistant


@router.get("/assistants", response_model=list[AssistantOut])
def list_assistants(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    # Zostaje dla stron, które grupują rozmowy po asystencie - zawsze jeden element.
    return [account_assistant(db, current_user)]


@router.get("/assistant", response_model=AssistantOut)
def get_assistant(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return account_assistant(db, current_user)


def _ensure_phone_number_free(db: DbSession, phone_number: str, assistant_id: int | None = None) -> None:
    # Numer identyfikuje asystenta przy połączeniu przychodzącym, więc musi być unikalny w całym systemie.
    taken = db.scalar(
        select(Assistant.id).where(Assistant.phone_number == phone_number, Assistant.id != assistant_id)
    )
    if taken:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ten numer telefonu jest już przypisany do innego konta.",
        )


@router.patch("/assistant", response_model=AssistantOut)
def update_assistant(
    payload: AssistantUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    assistant = account_assistant(db, current_user)
    previous_phone_number = assistant.phone_number

    data = payload.model_dump(exclude_unset=True)
    if data.get("phone_number"):
        _ensure_phone_number_free(db, data["phone_number"], assistant.id)
    for field, value in data.items():
        setattr(assistant, field, value)

    db.commit()
    db.refresh(assistant)

    if assistant.phone_number != previous_phone_number:
        sync_phone_numbers(db)
    return assistant


@router.get("/locations", response_model=list[LocationOut], dependencies=[Depends(require_module(VENUES))])
def list_locations(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    _ensure_demo_data(db, current_user)

    return db.scalars(
        select(Location).where(*visible_location_conditions(db, current_user)).order_by(Location.id)
    ).all()


@router.post("/locations", response_model=LocationOut, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_module(VENUES))])
def create_location(
    payload: LocationCreate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    workspace = workspace_for(db, current_user)
    location = Location(
        user_id=current_user.id,
        venue_type=workspace.venue_type,
        name=payload.name,
        address=payload.address,
        description=payload.description,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    db.add(location)
    db.flush()
    if not workspace.use_rooms:
        ensure_whole_location_resources(db, current_user.id)
    venue_type = VENUE_TYPES_BY_KEY[workspace.venue_type]
    if venue_type.uses_services:
        # Punkt usługowy / gabinet bez stanowiska nie ma kalendarza ani wolnych terminów - zaczynamy od jednego.
        db.add(Resource(location_id=location.id, name=f"{venue_type.resource_label[0].capitalize()} 1", capacity=1, price=0))
    db.commit()
    db.refresh(location)
    return location


def _mark_cleaning_state(db: DbSession, resources: list[ResourceOut]) -> list[ResourceOut]:
    dirty = rooms_needing_cleaning(db, [resource.id for resource in resources])
    for resource in resources:
        resource.needs_cleaning = resource.id in dirty
    return resources


def _current_booking(resource: Resource) -> Booking | None:
    today = date.today()
    return next((b for b in resource.bookings if b.check_in <= today <= b.check_out), None)


def _resource_out(resource: Resource) -> ResourceOut:
    current = _current_booking(resource)
    return ResourceOut(
        id=resource.id,
        name=resource.name,
        capacity=resource.capacity,
        price=resource.price,
        description=resource.description,
        is_active=resource.is_active,
        current_booking=BookingOut.model_validate(current) if current else None,
    )


def _resources_out(db: DbSession, resources: list[Resource]) -> list[ResourceOut]:
    return _mark_cleaning_state(db, [_resource_out(resource) for resource in resources])


def _get_location_with_resources(db: DbSession, user: User, location_id: int) -> Location:
    location = db.scalar(
        select(Location)
        .where(Location.id == location_id, *visible_location_conditions(db, user))
        .options(selectinload(Location.resources).selectinload(Resource.bookings))
    )
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")
    return location


def _location_detail_out(db: DbSession, location: Location) -> LocationDetailOut:
    return LocationDetailOut(
        id=location.id,
        name=location.name,
        address=location.address,
        description=location.description,
        latitude=location.latitude,
        longitude=location.longitude,
        resources=_resources_out(db, mode_resources(location.resources, load_workspace(db, location.user_id))),
    )


@router.get("/locations/{location_id}", response_model=LocationDetailOut, dependencies=[Depends(require_module(VENUES))])
def get_location_detail(
    location_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    _ensure_demo_data(db, current_user)
    return _location_detail_out(db, _get_location_with_resources(db, current_user, location_id))


@router.put("/locations/{location_id}", response_model=LocationDetailOut, dependencies=[Depends(require_module(VENUES))])
def update_location(
    location_id: PathId,
    payload: LocationCreate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    location = _get_location_with_resources(db, current_user, location_id)

    location.name = payload.name
    location.address = payload.address
    location.description = payload.description
    location.latitude = payload.latitude
    location.longitude = payload.longitude
    db.commit()
    db.refresh(location)
    return _location_detail_out(db, location)


@router.post(
    "/locations/{location_id}/resources",
    response_model=ResourceOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_module(VENUES))],
)
def create_resource(
    location_id: PathId,
    payload: ResourceCreate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    location = _get_owned_location(db, current_user, location_id)
    if not workspace_for(db, current_user).use_rooms:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Lokale nie mają pokoi - włącz je w konfiguratorze.")

    resource = Resource(location_id=location.id, **payload.model_dump())
    db.add(resource)
    db.commit()
    db.refresh(resource)
    return _resource_out(resource)


@router.put("/resources/{resource_id}", response_model=ResourceOut, dependencies=[Depends(require_module(VENUES))])
def update_resource(
    resource_id: PathId,
    payload: ResourceCreate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    resource = _get_owned_resource(db, current_user, resource_id)
    for field, value in payload.model_dump().items():
        setattr(resource, field, value)
    db.commit()
    db.refresh(resource)
    return _resources_out(db, [resource])[0]


@router.patch(
    "/resources/{resource_id}/active", response_model=ResourceOut, dependencies=[Depends(require_module(VENUES))]
)
def set_resource_active(
    resource_id: PathId,
    payload: ResourceActiveUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    """Dezaktywacja zostawia zasób i jego rezerwacje, ale chowa go przed asystentami i sprzątającymi."""
    resource = _get_owned_resource(db, current_user, resource_id)
    resource.is_active = payload.is_active
    db.commit()
    db.refresh(resource)
    return _resources_out(db, [resource])[0]


@router.put(
    "/resources/{resource_id}/cleaning", response_model=ResourceOut, dependencies=[Depends(require_module(CLEANING))]
)
def set_resource_cleaning_state(
    resource_id: PathId,
    payload: RoomCleaningStateUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    """Właściciel ręcznie oznacza pokój jako posprzątany albo jako wymagający sprzątania."""
    resource = _get_owned_resource(db, current_user, resource_id)
    is_dirty = resource.id in rooms_needing_cleaning(db, [resource.id])

    if payload.needs_cleaning and not is_dirty:
        resource.manual_dirty_at = datetime.now(timezone.utc).replace(tzinfo=None)
    elif not payload.needs_cleaning and is_dirty:
        # Wpis w dzienniku sprzątania - tak samo jak przy oznaczeniu przez serwis sprzątający.
        db.add(RoomCleaning(room_id=resource.id, cleaned_by_id=current_user.id))
        resource.manual_dirty_at = None
    db.commit()
    db.refresh(resource)
    return _resources_out(db, [resource])[0]


@router.delete(
    "/resources/{resource_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_module(VENUES))]
)
def delete_resource(
    resource_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    resource = _get_owned_resource(db, current_user, resource_id)
    if resource.is_whole_location:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Nie można usunąć całego lokalu.")
    db.delete(resource)
    db.commit()


@router.get("/resources", response_model=list[ResourceOption], dependencies=[Depends(require_module(VENUES))])
def list_resources(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    _ensure_demo_data(db, current_user)

    rows = db.execute(
        select(Resource.id, Resource.name, Location.id, Location.name, Resource.is_active)
        .join(Location, Resource.location_id == Location.id)
        .where(*visible_location_conditions(db, current_user), resource_mode_condition(workspace_for(db, current_user)))
        .order_by(Location.name, Resource.name)
    ).all()
    return [
        ResourceOption(
            id=resource_id,
            name=resource_name,
            location_id=location_id,
            location_name=location_name,
            is_active=is_active,
        )
        for resource_id, resource_name, location_id, location_name, is_active in rows
    ]


@router.get("/bookings", response_model=list[BookingDetailOut], dependencies=[Depends(require_module(RESERVATIONS))])
def list_bookings(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    _ensure_demo_data(db, current_user)
    return _booking_details(db, current_user)


def _booking_details(db: DbSession, user: User, booking_id: int | None = None, from_calls: bool = False):
    query = (
        select(Booking, Resource.name, Resource.location_id, Location.name, Assistant.name, Offering.name)
        .join(Resource, Booking.resource_id == Resource.id)
        .join(Location, Resource.location_id == Location.id)
        .outerjoin(Assistant, Booking.assistant_id == Assistant.id)
        .outerjoin(Offering, Booking.offering_id == Offering.id)
        .where(*visible_location_conditions(db, user))
        .order_by(Booking.start_at)
    )
    if booking_id is not None:
        query = query.where(Booking.id == booking_id)
    if from_calls:
        query = query.where(Booking.call_id.is_not(None))

    # Tryb „cały lokal”: rezerwacje pokoi sprzed przełączenia pokazujemy jako rezerwacje lokalu - nadal blokują
    # ten termin, a zapis zmian przenosi je na zasób „cały lokal”.
    whole_by_location: dict[int, int] = {}
    if not workspace_for(db, user).use_rooms:
        whole_by_location = dict(
            db.execute(
                select(Resource.location_id, Resource.id)
                .join(Location, Resource.location_id == Location.id)
                .where(*visible_location_conditions(db, user), Resource.is_whole_location.is_(True))
            ).all()
        )

    return [
        BookingDetailOut(
            id=booking.id,
            guest_name=booking.guest_name,
            guest_phone=booking.guest_phone,
            status=booking.status,
            call_id=booking.call_id,
            start_at=booking.start_at,
            end_at=booking.end_at,
            check_in=booking.check_in,
            check_out=booking.check_out,
            party_size=booking.party_size,
            offering_id=booking.offering_id,
            offering_name=offering_name,
            resource_id=whole_by_location.get(location_id, booking.resource_id),
            resource_name=WHOLE_LOCATION_NAME if location_id in whole_by_location else resource_name,
            location_id=location_id,
            location_name=location_name,
            assistant_id=booking.assistant_id,
            assistant_name=assistant_name,
        )
        for booking, resource_name, location_id, location_name, assistant_name, offering_name in db.execute(
            query
        ).all()
    ]


def _validate_booking(
    db: DbSession,
    user: User,
    payload: NightBookingWrite,
    exclude_id: int | None = None,
    check_cleaning: bool = True,
) -> str:
    """Zwraca oczyszczone imię gościa; rzuca 404/409/422, gdy dane są niepoprawne."""
    _get_owned_resource(db, user, payload.resource_id)

    guest_name = payload.guest_name.strip()
    if not guest_name:
        raise HTTPException(status_code=422, detail="Guest name is required")
    if payload.check_out <= payload.check_in:
        raise HTTPException(status_code=422, detail="Check-out must be after check-in")

    overlap = Booking.overlapping(payload.resource_id, *stay_bounds(payload.check_in, payload.check_out))
    if exclude_id is not None:
        overlap = overlap.where(Booking.id != exclude_id)
    if db.scalar(overlap.limit(1)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Resource is already booked in this period")
    if check_cleaning and room_blocked_for_stay(db, payload.resource_id, payload.check_in, payload.check_out):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Room needs cleaning")
    return guest_name


@router.post(
    "/bookings",
    response_model=BookingDetailOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_module(RESERVATIONS))],
)
def create_booking(
    payload: BookingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    # Rezerwacja ręczna: bez asystenta, od razu potwierdzona.
    booking_id = save_new_booking(db, current_user, payload, assistant_id=None, call_id=None)
    return _booking_details(db, current_user, booking_id)[0]


def _guest_fields(payload) -> tuple[str, str | None]:
    guest_name = payload.guest_name.strip()
    if not guest_name:
        raise HTTPException(status_code=422, detail="Guest name is required")
    return guest_name, (payload.guest_phone or "").strip() or None


def _check_kind(db: DbSession, user: User, payload) -> None:
    """Rodzaj rezerwacji musi pasować do typu lokali konta (noclegi - noce, pozostałe - godziny)."""
    unit = VENUE_TYPES_BY_KEY[workspace_for(db, user).venue_type].unit
    if payload.kind != unit:
        raise HTTPException(status_code=422, detail="Booking kind does not match venue type")


def _slot_request(db: DbSession, user: User, payload: SlotBookingWrite):
    workspace = workspace_for(db, user)
    venue_type = VENUE_TYPES_BY_KEY[workspace.venue_type]
    try:
        return resolve_slot_request(
            db,
            workspace.owner_id,
            workspace.venue_type,
            payload.resource_id,
            payload.start_at,
            payload.party_size,
            payload.offering_id,
            uses_party_size=venue_type.uses_party_size,
            uses_services=venue_type.uses_services,
            enforce_hours=False,
        )
    except SlotError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None


def save_new_booking(db: DbSession, user: User, payload, assistant_id: int | None, call_id: int | None) -> int:
    """Rezerwacja wprowadzona przez właściciela (ręcznie albo na podstawie rozmowy) - od razu potwierdzona."""
    _check_kind(db, user, payload)
    guest_name, guest_phone = _guest_fields(payload)
    if payload.kind == "slot":
        request = _slot_request(db, user, payload)
        booking_id = insert_slot_booking(
            db, request, guest_name, guest_phone, status="confirmed", assistant_id=assistant_id, call_id=call_id
        )
        if booking_id is None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ten termin jest już zajęty.")
        return booking_id

    _validate_booking(db, user, payload)
    start_at, end_at = stay_bounds(payload.check_in, payload.check_out)
    booking = Booking(
        resource_id=payload.resource_id,
        guest_name=guest_name,
        guest_phone=guest_phone,
        start_at=start_at,
        end_at=end_at,
        assistant_id=assistant_id,
        status="confirmed",
        call_id=call_id,
    )
    db.add(booking)
    db.commit()
    return booking.id


def _get_owned_booking(db: DbSession, user: User, booking_id: int) -> Booking:
    booking = db.scalar(
        select(Booking)
        .join(Resource, Booking.resource_id == Resource.id)
        .join(Location, Resource.location_id == Location.id)
        .where(Booking.id == booking_id, *visible_location_conditions(db, user))
    )
    if not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    return booking


@router.post(
    "/bookings/{booking_id}/confirm",
    response_model=BookingDetailOut,
    dependencies=[Depends(require_module(RESERVATIONS))],
)
def confirm_booking(
    booking_id: PathId,
    payload: BookingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    """Zapisuje ewentualne poprawki właściciela i potwierdza rezerwację przyjętą przez asystenta."""
    result = update_booking(booking_id, payload, current_user, db)
    booking = _get_owned_booking(db, current_user, booking_id)
    booking.status = "confirmed"
    db.commit()
    result.status = "confirmed"
    return result


@router.delete(
    "/bookings/{booking_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_module(RESERVATIONS))],
)
def reject_booking(
    booking_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    """Odrzuca rezerwację czekającą na potwierdzenie - termin wraca do puli wolnych."""
    booking = _get_owned_booking(db, current_user, booking_id)
    if booking.status != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only pending bookings can be rejected")
    db.delete(booking)
    db.commit()


@router.patch(
    "/bookings/{booking_id}", response_model=BookingDetailOut, dependencies=[Depends(require_module(RESERVATIONS))]
)
def update_booking(
    booking_id: PathId,
    payload: BookingWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    booking = _get_owned_booking(db, current_user, booking_id)
    _check_kind(db, current_user, payload)

    if payload.kind == "slot":
        guest_name, guest_phone = _guest_fields(payload)
        request = _slot_request(db, current_user, payload)
        overlap = Booking.overlapping(request.resource.id, request.start_at, request.end_at).where(
            Booking.id != booking.id
        )
        if db.scalar(overlap.limit(1)) is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Ten termin jest już zajęty.")
        booking.resource_id = request.resource.id
        booking.start_at, booking.end_at = request.start_at, request.end_at
        booking.party_size = request.party_size
        booking.offering_id = request.offering.id if request.offering else None
        booking.guest_name, booking.guest_phone = guest_name, guest_phone
        db.commit()
        return _booking_details(db, current_user, booking.id)[0]

    # Sam pobyt gościa, który już mieszka w pokoju, edytować można zawsze - sprawdzamy tylko zmianę zasobu lub dat.
    moved = (booking.resource_id, booking.check_in, booking.check_out) != (
        payload.resource_id,
        payload.check_in,
        payload.check_out,
    )
    guest_name = _validate_booking(db, current_user, payload, exclude_id=booking.id, check_cleaning=moved)
    booking.resource_id = payload.resource_id
    booking.guest_name = guest_name
    booking.guest_phone = (payload.guest_phone or "").strip() or None
    booking.start_at, booking.end_at = stay_bounds(payload.check_in, payload.check_out)
    db.commit()
    return _booking_details(db, current_user, booking.id)[0]


@router.get("/free-slots", response_model=list[FreeSlotOut], dependencies=[Depends(require_module(RESERVATIONS))])
def list_free_slots(
    location_id: int = Query(ge=1, le=MAX_DB_ID),
    day: date = Query(),
    party_size: int | None = Query(default=None, ge=1, le=50),
    offering_id: int | None = Query(default=None, ge=1, le=MAX_DB_ID),
    resource_id: int | None = Query(default=None, ge=1, le=MAX_DB_ID),
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    """Wolne godziny w lokalu w danym dniu (rezerwacje na godziny) - podpowiedź w formularzu rezerwacji."""
    if day > date.today() + timedelta(days=MAX_DAYS_AHEAD):
        return []
    location = db.scalar(
        select(Location)
        .where(Location.id == location_id, *visible_location_conditions(db, current_user))
        .options(selectinload(Location.resources), selectinload(Location.offerings).selectinload(Offering.resources))
    )
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")
    offering = next((o for o in location.offerings if o.id == offering_id), None) if offering_id else None
    if offering_id and offering is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Offering not found")
    slots = free_slots_for_day(db, load_profile(db, current_user.id), location, day, party_size, offering, resource_id)
    return [
        FreeSlotOut(
            resource_id=resource.id,
            resource_name=resource.name,
            location_id=location.id,
            location_name=location.name,
            start_at=start,
            end_at=end,
        )
        for start, end, resource in slots
    ]


@router.get("/usage/me", response_model=UsageOut)
def get_usage(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    _ensure_demo_data(db, current_user)

    usage = db.scalar(select(ClientUsage).where(ClientUsage.user_id == current_user.id))
    return usage
