from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session as DbSession

from app.core import patient_cards
from app.core.modules import PATIENT_CARDS
from app.database import get_db
from app.endpoints.deps import get_current_manager, get_current_viewer, require_module
from app.models import User
from app.schemas import PatientCardOut, PatientCardWrite, PathId

router = APIRouter(
    prefix="/api/patient-cards", tags=["patient-cards"], dependencies=[Depends(require_module(PATIENT_CARDS))]
)


@router.get("/{booking_id}", response_model=PatientCardOut)
def get_patient_card(
    booking_id: PathId,
    current_user: User = Depends(get_current_viewer),
    db: DbSession = Depends(get_db),
):
    return patient_cards.get_patient_card(db, current_user, booking_id)


@router.put("/{booking_id}", response_model=PatientCardOut)
def save_patient_card(
    booking_id: PathId,
    payload: PatientCardWrite,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return patient_cards.save_patient_card(db, current_user, booking_id, payload)


@router.get("/{booking_id}/pdf")
def get_patient_card_pdf(
    booking_id: PathId,
    current_user: User = Depends(get_current_viewer),
    db: DbSession = Depends(get_db),
):
    return Response(
        content=patient_cards.patient_card_pdf(db, current_user, booking_id),
        media_type="application/pdf",
        # Bez danych pacjenta w nazwie pliku i bez kopii w pamięci podręcznej przeglądarki.
        headers={
            "Content-Disposition": f'attachment; filename="karta-pacjenta-{booking_id}.pdf"',
            "Cache-Control": "no-store",
        },
    )
