from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.assistants import ensure_client_usage
from app.auth import get_current_manager, get_current_user
from app.database import get_db
from app.models import AccountModule, ClientUsage, User
from app.modules import (
    ASSISTANT,
    CLEANING,
    KNOWLEDGE,
    MODULES,
    RESERVATIONS,
    VENUES,
    AssistantModuleConfig,
    ReservationsModuleConfig,
    VenuesModuleConfig,
    Workspace,
    ensure_whole_location_resources,
    owner_id_for,
    load_workspace,
    save_module,
)
from app.roles import MANAGER_ROLES
from app.schemas import (
    MAX_ASSISTANTS,
    MINUTES_PER_ASSISTANT,
    ModuleOut,
    VenueOut,
    VenueTypeOut,
    WorkspaceOut,
    WorkspaceSettingsOut,
    WorkspaceUpdate,
)
from app.venue_types import ACCOMMODATION, VENUE_TYPES, VENUE_TYPES_BY_KEY

# Konfigurator systemu: klient wybiera moduły (klocki) i ich ustawienia.
router = APIRouter(prefix="/api/workspace", tags=["workspace"])


def _workspace_out(db: DbSession, user: User, workspace: Workspace) -> WorkspaceOut:
    modules = [
        ModuleOut(
            key=module.key,
            name=module.name,
            description=module.description,
            core=module.core,
            requires=list(module.requires),
            venue_types=list(module.venue_types),
            requires_rooms=module.requires_rooms,
            chosen=workspace.chosen.get(module.key, False),
            enabled=workspace.has(module.key),
        )
        for module in MODULES
    ]
    venue_type = VENUE_TYPES_BY_KEY[workspace.venue_type]
    venue = VenueOut(
        type=venue_type.key,
        unit=venue_type.unit,
        resource_singular=venue_type.resource_label[0] if workspace.use_rooms else "lokal",
        resource_plural=venue_type.resource_label[1] if workspace.use_rooms else "lokale",
        hours_label=venue_type.hours_label,
        uses_party_size=venue_type.uses_party_size,
        uses_services=venue_type.uses_services,
        resource_has_price=venue_type.resource_has_price,
        use_rooms=workspace.use_rooms,
    )
    if user.role not in MANAGER_ROLES or workspace.owner_id is None:
        return WorkspaceOut(modules=modules, venue=venue)

    return WorkspaceOut(
        modules=modules,
        venue=venue,
        settings=WorkspaceSettingsOut(
            assistant_count=workspace.assistant_count,
            max_assistants=MAX_ASSISTANTS,
            minutes_per_assistant=MINUTES_PER_ASSISTANT,
            minutes_included=workspace.minutes_included,
            venue_type=workspace.venue_type,
            require_confirmation=workspace.require_confirmation,
            record_calls=workspace.record_calls,
            use_rooms=workspace.use_rooms,
            # Wiersze account_modules zapisuje wyłącznie PUT /api/workspace, czyli zatwierdzenie konfiguratora.
            configured=db.scalar(
                select(AccountModule.id).where(AccountModule.user_id == workspace.owner_id).limit(1)
            )
            is not None,
            venue_types=[
                VenueTypeOut(key=venue_type.key, label=venue_type.label, available=venue_type.available)
                for venue_type in VENUE_TYPES
            ],
        ),
    )


@router.get("", response_model=WorkspaceOut)
def get_workspace(current_user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    if current_user.role in MANAGER_ROLES:
        ensure_client_usage(db, current_user)
    return _workspace_out(db, current_user, load_workspace(db, owner_id_for(current_user)))


def _reject(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


@router.put("", response_model=WorkspaceOut)
def update_workspace(
    payload: WorkspaceUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    ensure_client_usage(db, current_user)
    previous = load_workspace(db, current_user.id)

    # Typ lokali wybrany wcześniej zostaje dozwolony, nawet jeśli nie jest już oferowany nowym klientom.
    if not VENUE_TYPES_BY_KEY[payload.venue_type].available and payload.venue_type != previous.venue_type:
        raise _reject("Ten typ lokali nie jest jeszcze dostępny.")
    # Jedno konto = jeden typ lokali. Zmiana typu niczego nie usuwa: każdy lokal pamięta swój typ,
    # a konto widzi tylko lokale aktualnego typu (pozostałe wracają po powrocie do poprzedniego typu).
    if (payload.reservations or payload.cleaning) and not payload.venues:
        raise _reject("Kalendarz i serwis sprzątający wymagają modułu lokali.")
    if payload.cleaning and payload.venue_type != ACCOMMODATION:
        raise _reject("Serwis sprzątający jest dostępny tylko dla noclegów.")
    # Pokoje wyłączyć można tylko w noclegach; w pozostałych branżach ustawienie jest ignorowane.
    use_rooms = payload.use_rooms or payload.venue_type != ACCOMMODATION
    if payload.cleaning and not use_rooms:
        raise _reject("Serwis sprzątający wymaga pokoi w lokalach.")

    save_module(
        db,
        current_user.id,
        ASSISTANT,
        True,
        AssistantModuleConfig(assistant_count=payload.assistant_count, record_calls=payload.record_calls),
    )
    save_module(
        db,
        current_user.id,
        VENUES,
        payload.venues,
        VenuesModuleConfig(venue_type=payload.venue_type, use_rooms=use_rooms),
    )
    if not use_rooms:
        # Pokoje zostają w bazie (ukryte) - lokale dostają zasób „cały lokal”, na który idą rezerwacje.
        ensure_whole_location_resources(db, current_user.id)
    save_module(db, current_user.id, KNOWLEDGE, payload.knowledge)
    save_module(
        db,
        current_user.id,
        RESERVATIONS,
        payload.reservations,
        ReservationsModuleConfig(require_confirmation=payload.require_confirmation),
    )
    save_module(db, current_user.id, CLEANING, payload.cleaning)

    # Pula minut wynika wprost z liczby asystentów.
    usage = db.scalar(select(ClientUsage).where(ClientUsage.user_id == current_user.id))
    if usage:
        usage.minutes_included = payload.assistant_count * MINUTES_PER_ASSISTANT
    else:
        db.add(
            ClientUsage(
                user_id=current_user.id,
                minutes_used=0,
                minutes_included=payload.assistant_count * MINUTES_PER_ASSISTANT,
            )
        )

    db.commit()
    return _workspace_out(db, current_user, load_workspace(db, current_user.id))
