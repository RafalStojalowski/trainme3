"""Główne informacje o firmie (całe konto) i szczegóły poszczególnych lokali.

Oba dokumenty trafiają do wiedzy asystenta przed każdą rozmową (app/voice/prompt.py). Szczegóły lokalu
uzupełniają główne informacje: własne godziny otwarcia zastępują domyślne, dni zamknięte się sumują.
"""

import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.auth import get_current_manager
from app.database import get_db
from app.models import BusinessProfile as BusinessProfileRow
from app.models import Location, User
from app.modules import VENUES, load_workspace, require_module, visible_location_conditions
from app.schemas import (
    WEEKDAY_KEYS,
    BusinessProfile,
    BusinessProfileOut,
    LocationDetails,
    LocationDetailsOut,
    OpeningHours,
    PathId,
)
from app.venue_types import VENUE_TYPES_BY_KEY

router = APIRouter(prefix="/api", tags=["business"])

WEEKDAY_NAMES = {
    "mon": "poniedziałek",
    "tue": "wtorek",
    "wed": "środa",
    "thu": "czwartek",
    "fri": "piątek",
    "sat": "sobota",
    "sun": "niedziela",
}
# Do promptu trafiają tylko najbliższe dni zamknięte - lista z całego roku niepotrzebnie wydłużałaby instrukcje.
PROMPT_CLOSED_DATES = 15


def load_profile(db: DbSession, owner_id: int | None) -> BusinessProfile:
    row = db.scalar(select(BusinessProfileRow).where(BusinessProfileRow.user_id == owner_id)) if owner_id else None
    if not row:
        return BusinessProfile()
    try:
        return BusinessProfile.model_validate_json(row.data)
    except ValidationError:
        # Zapis sprzed zmiany schematu - lepiej pokazać puste dane niż zerwać rozmowę.
        return BusinessProfile()


def load_location_details(location: Location) -> LocationDetails:
    if not location.details:
        return LocationDetails()
    try:
        return LocationDetails.model_validate_json(location.details)
    except ValidationError:
        return LocationDetails()


def opening_hours_for(profile: BusinessProfile, details: LocationDetails) -> OpeningHours:
    return details.opening_hours if details.opening_hours is not None else profile.opening_hours


def closed_dates_for(profile: BusinessProfile, details: LocationDetails) -> list[datetime.date]:
    return sorted(set(profile.closed_dates) | set(details.closed_dates))


def booking_minutes_for(profile: BusinessProfile, details: LocationDetails) -> int:
    return details.booking_minutes if details.booking_minutes is not None else profile.booking_minutes


# --- Tekst dla asystenta ---


def _hhmm(value: datetime.time) -> str:
    return f"{value.hour}:{value.minute:02d}"


def hours_text(hours: OpeningHours) -> str:
    days = []
    for key in WEEKDAY_KEYS:
        ranges = getattr(hours, key)
        value = ", ".join(f"{_hhmm(r.open)}-{_hhmm(r.close)}" for r in ranges) if ranges else "nieczynne"
        days.append(f"{WEEKDAY_NAMES[key]} {value}")
    return "; ".join(days)


def _has_hours(hours: OpeningHours) -> bool:
    return any(getattr(hours, key) for key in WEEKDAY_KEYS)


def _upcoming(dates: list[datetime.date]) -> list[str]:
    today = datetime.date.today()
    return [d.isoformat() for d in sorted(dates) if d >= today][:PROMPT_CLOSED_DATES]


def business_text(profile: BusinessProfile, hours_label: str) -> str:
    """Sekcja promptu z głównymi informacjami. Puste pola pomijamy - asystent nie zgaduje brakujących danych."""
    lines = []
    if profile.display_name:
        lines.append(f"Nazwa: {profile.display_name}")
    contact = [
        f"telefon {profile.phone}" if profile.phone else "",
        f"e-mail {profile.email}" if profile.email else "",
        f"strona {profile.website}" if profile.website else "",
    ]
    if any(contact):
        lines.append("Kontakt: " + ", ".join(item for item in contact if item))
    if _has_hours(profile.opening_hours):
        lines.append(f"{hours_label}: {hours_text(profile.opening_hours)}")
    closed = _upcoming(profile.closed_dates)
    if closed:
        lines.append("Dni zamknięte: " + ", ".join(closed))
    if profile.general_info:
        lines.append(profile.general_info)
    return "\n".join(lines)


def location_details_text(details: LocationDetails, hours_label: str) -> str:
    """Dopisek do opisu lokalu w prompcie - tylko to, co różni lokal od głównych informacji."""
    lines = []
    if details.phone:
        lines.append(f"telefon lokalu {details.phone}")
    if details.opening_hours is not None:
        lines.append(f"{hours_label.lower()}: {hours_text(details.opening_hours)}")
    closed = _upcoming(details.closed_dates)
    if closed:
        lines.append("dodatkowo zamknięte: " + ", ".join(closed))
    if details.extra_info:
        lines.append(details.extra_info)
    return "\n".join(f"  {line}" for line in lines)


# --- API ---


def _venue_type(db: DbSession, owner_id: int):
    return VENUE_TYPES_BY_KEY[load_workspace(db, owner_id).venue_type]


@router.get("/business-profile", response_model=BusinessProfileOut)
def get_business_profile(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    venue_type = _venue_type(db, current_user.id)
    return BusinessProfileOut(
        profile=load_profile(db, current_user.id),
        venue_type=venue_type.key,
        booking_unit=venue_type.unit,
        hours_label=venue_type.hours_label,
    )


@router.put("/business-profile", response_model=BusinessProfileOut)
def update_business_profile(
    payload: BusinessProfile,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    row = db.scalar(select(BusinessProfileRow).where(BusinessProfileRow.user_id == current_user.id))
    if not row:
        row = BusinessProfileRow(user_id=current_user.id, data="{}")
        db.add(row)
    row.data = payload.model_dump_json()
    db.commit()
    return get_business_profile(current_user, db)


def _get_owned_location(db: DbSession, user: User, location_id: int) -> Location:
    location = db.scalar(select(Location).where(Location.id == location_id, *visible_location_conditions(db, user)))
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found")
    return location


def _details_out(db: DbSession, user: User, location: Location) -> LocationDetailsOut:
    venue_type = _venue_type(db, user.id)
    profile = load_profile(db, user.id)
    return LocationDetailsOut(
        location_id=location.id,
        location_name=location.name,
        details=load_location_details(location),
        default_opening_hours=profile.opening_hours,
        default_booking_minutes=profile.booking_minutes,
        booking_unit=venue_type.unit,
        hours_label=venue_type.hours_label,
    )


@router.get(
    "/locations/{location_id}/details",
    response_model=LocationDetailsOut,
    dependencies=[Depends(require_module(VENUES))],
)
def get_location_details(
    location_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return _details_out(db, current_user, _get_owned_location(db, current_user, location_id))


@router.put(
    "/locations/{location_id}/details",
    response_model=LocationDetailsOut,
    dependencies=[Depends(require_module(VENUES))],
)
def update_location_details(
    location_id: PathId,
    payload: LocationDetails,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    location = _get_owned_location(db, current_user, location_id)
    # Puste szczegóły zapisujemy jako NULL - lokal w całości korzysta wtedy z głównych informacji.
    location.details = None if payload == LocationDetails() else payload.model_dump_json()
    db.commit()
    db.refresh(location)
    return _details_out(db, current_user, location)
