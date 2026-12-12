"""Karta pacjenta (gabinety): dokument do wizyty, którą asystent umówił w rozmowie.

Dane wizyty pochodzą zawsze wprost z rezerwacji, więc po jej zmianie karta pokazuje aktualny termin. Dane pacjenta
startują z rezerwacji, a po pierwszym zapisie z tabeli patient_cards. Wygląd PDF: app/core/patient_card_pdf.py.
"""

import datetime

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session as DbSession

from app.core.bookings import booking_details
from app.core.business import load_profile
from app.core.calls import as_utc
from app.core.errors import NotFoundError
from app.core.patient_card_pdf import render_patient_card
from app.models import Call, PatientCard, User
from app.schemas import BookingDetailOut, PatientCardOut, PatientCardWrite, PatientData, PatientVisitOut


def _get_owned_visit(db: DbSession, user: User, booking_id: int) -> BookingDetailOut:
    """Wizyta z konta użytkownika umówiona w rozmowie - ręcznie dodane rezerwacje nie mają karty."""
    bookings = booking_details(db, user, booking_id, from_calls=True)
    if not bookings:
        raise NotFoundError("Visit not found")
    return bookings[0]


def _initial_patient(visit: BookingDetailOut) -> PatientData:
    phone = "".join(ch for ch in visit.guest_phone or "" if ch.isdigit() or ch == "+")
    if len(phone) == 9 and phone.isdigit():
        phone = f"+48{phone}"
    return PatientData(full_name=visit.guest_name, phone=phone or None)


def get_patient_card(db: DbSession, user: User, booking_id: int) -> PatientCardOut:
    visit = _get_owned_visit(db, user, booking_id)
    card = db.scalar(select(PatientCard).where(PatientCard.booking_id == visit.id))
    profile = load_profile(db, user.id)
    call = db.get(Call, visit.call_id)
    return PatientCardOut(
        booking_id=visit.id,
        call_id=visit.call_id,
        call_started_at=as_utc(call.started_at),
        clinic_name=profile.display_name or visit.location_name,
        clinic_contact=", ".join(value for value in (profile.phone, profile.email) if value),
        visit=PatientVisitOut(
            start_at=visit.start_at,
            end_at=visit.end_at,
            service=visit.offering_name,
            specialist=visit.resource_name,
            location=visit.location_name,
            status=visit.status,
        ),
        patient=PatientData.model_validate_json(card.data) if card else _initial_patient(visit),
        updated_at=as_utc(card.updated_at) if card else None,
    )


def save_patient_card(db: DbSession, user: User, booking_id: int, payload: PatientCardWrite) -> PatientCardOut:
    visit = _get_owned_visit(db, user, booking_id)
    values = {
        "data": payload.model_dump_json(),
        "updated_at": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
    }
    # Jedno polecenie: dwa równoległe pierwsze zapisy nie zderzą się na unikalnym booking_id.
    db.execute(
        insert(PatientCard)
        .values(booking_id=visit.id, **values)
        .on_conflict_do_update(index_elements=[PatientCard.booking_id], set_=values)
    )
    db.commit()
    return get_patient_card(db, user, booking_id)


def patient_card_pdf(db: DbSession, user: User, booking_id: int) -> bytes:
    return render_patient_card(get_patient_card(db, user, booking_id))
