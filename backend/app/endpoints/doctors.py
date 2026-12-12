from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session as DbSession

from app.core import doctors
from app.database import get_db
from app.endpoints.deps import get_current_manager
from app.models import User
from app.schemas import DoctorAccountCreate, DoctorAccountOut, DoctorLink, DoctorOut, DoctorPasswordReset, PathId

# Lekarze gabinetu i ich konta (podgląd bez edycji). Konta zakłada i usuwa właściciel gabinetu,
# a lokalizacje i godziny pracy zapisuje /api/specialists.
router = APIRouter(prefix="/api/doctors", tags=["doctors"])


@router.get("", response_model=list[DoctorOut])
def list_doctors(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return doctors.list_doctors(db, current_user)


@router.post("", response_model=DoctorAccountOut, status_code=status.HTTP_201_CREATED)
def create_doctor(
    payload: DoctorAccountCreate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return doctors.create_doctor(db, current_user, payload)


@router.put("/{doctor_id}/specialist", status_code=status.HTTP_204_NO_CONTENT)
def link_doctor(
    doctor_id: PathId,
    payload: DoctorLink,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    doctors.link_doctor(db, current_user, doctor_id, payload)


@router.put("/{doctor_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    doctor_id: PathId,
    payload: DoctorPasswordReset,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    doctors.reset_password(db, current_user, doctor_id, payload)


@router.delete("/{doctor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_doctor(
    doctor_id: PathId,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    doctors.delete_doctor(db, current_user, doctor_id)
