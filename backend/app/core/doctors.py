"""Lekarze gabinetu: jedna osoba to specjalista (lokalizacje i godziny pracy, app/core/specialists.py) oraz konto
do logowania (Specialist.account_id), które daje podgląd systemu właściciela - tylko do odczytu.

Lekarz (rola `doctor`) jest przypisany do konta gabinetu przez `users.employer_id`. Odczyty idą przez
`data_owner_for` (zależność get_current_viewer), a wszystkie zapisy wymagają roli zarządzającej."""

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session as DbSession

from app.config import settings
from app.core.auth import email_taken, end_sessions
from app.core.errors import ConflictError, ForbiddenError, InvalidInputError, NotFoundError
from app.core.modules import workspace_for
from app.core.roles import DOCTOR, MANAGER_ROLES
from app.core.security import hash_password
from app.core.specialists import ensure_clinic, get_owned_specialist, list_specialists, unlink_account
from app.models import Location, RoomCleaning, Specialist, User
from app.schemas import DoctorAccountCreate, DoctorLink, DoctorOut, DoctorPasswordReset

MAX_DOCTOR_ACCOUNTS = 50


def data_owner_for(db: DbSession, user: User) -> User:
    """Konto, którego dane ogląda użytkownik: właściciel - swoje, lekarz - gabinetu, do którego jest przypisany."""
    if user.role in MANAGER_ROLES:
        return user
    if user.role == DOCTOR:
        # workspace_for nie wskazuje właściciela, gdy lekarz nie ma pracodawcy albo ten nie prowadzi gabinetu.
        owner_id = workspace_for(db, user).owner_id
        owner = db.get(User, owner_id) if owner_id is not None else None
        if owner and owner.role in MANAGER_ROLES:
            return owner
    raise ForbiddenError("Insufficient permissions")


def _accounts_query(user: User):
    return select(User).where(User.role == DOCTOR, User.employer_id == user.id)


def list_doctors(db: DbSession, user: User) -> list[DoctorOut]:
    """Lekarze gabinetu z przypisaniami i kontem, a na końcu konta, które nie mają jeszcze przypisanego lekarza."""
    specialists = list_specialists(db, user)
    accounts = {account.id: account for account in db.scalars(_accounts_query(user).order_by(User.full_name, User.id))}
    links = dict(
        db.execute(
            select(Specialist.id, Specialist.account_id).where(
                Specialist.user_id == user.id, Specialist.account_id.is_not(None)
            )
        ).all()
    )
    rows = [
        DoctorOut(specialist=specialist, account=accounts.pop(links.get(specialist.id), None))
        for specialist in specialists
    ]
    return rows + [DoctorOut(specialist=None, account=account) for account in accounts.values()]


def _get_owned_doctor(db: DbSession, user: User, doctor_id: int) -> User:
    doctor = db.scalar(_accounts_query(user).where(User.id == doctor_id))
    if not doctor:
        raise NotFoundError("Doctor not found")
    return doctor


def _link(db: DbSession, user: User, specialist: Specialist, account: User) -> None:
    """Lekarz ma najwyżej jedno konto, a konto należy do jednego lekarza (bez commit)."""
    if specialist.account_id not in (None, account.id) and db.scalar(
        _accounts_query(user).where(User.id == specialist.account_id)
    ):
        raise ConflictError("Doctor already has an account")
    unlink_account(db, account.id)
    specialist.account_id = account.id
    db.flush()


def link_doctor(db: DbSession, user: User, doctor_id: int, payload: DoctorLink) -> None:
    ensure_clinic(db, user)
    account = _get_owned_doctor(db, user, doctor_id)
    specialist, _ = get_owned_specialist(db, user, payload.specialist_id)
    _link(db, user, specialist, account)
    db.commit()


def create_doctor(db: DbSession, user: User, payload: DoctorAccountCreate) -> User:
    ensure_clinic(db, user)
    specialist, _ = get_owned_specialist(db, user, payload.specialist_id)
    full_name = payload.full_name.strip()
    if not full_name:
        raise InvalidInputError("Name cannot be empty")
    # Adres z ADMIN_EMAILS dostałby przy starcie serwera rolę administratora - z hasłem znanym właścicielowi gabinetu.
    if email_taken(db, payload.email) or payload.email.lower() in settings.admin_email_list:
        raise ConflictError("Email already registered")
    count = db.scalar(select(func.count(User.id)).where(User.role == DOCTOR, User.employer_id == user.id))
    if count >= MAX_DOCTOR_ACCOUNTS:
        raise ConflictError("Doctor account limit reached")

    doctor = User(
        email=payload.email,
        full_name=full_name,
        hashed_password=hash_password(payload.password),
        role=DOCTOR,
        employer_id=user.id,
    )
    db.add(doctor)
    db.flush()
    _link(db, user, specialist, doctor)
    db.commit()
    db.refresh(doctor)
    return doctor


def reset_password(db: DbSession, user: User, doctor_id: int, payload: DoctorPasswordReset) -> None:
    doctor = _get_owned_doctor(db, user, doctor_id)
    doctor.hashed_password = hash_password(payload.password)
    end_sessions(db, doctor.id)
    db.commit()


def delete_doctor(db: DbSession, user: User, doctor_id: int) -> None:
    doctor = _get_owned_doctor(db, user, doctor_id)
    unlink_account(db, doctor.id)
    if db.scalar(select(Location.id).where(Location.user_id == doctor.id).limit(1)):
        # Konto, które administrator zmienił z klienta na lekarza, ma własne dane - tylko odbieramy mu dostęp.
        doctor.employer_id = None
        end_sessions(db, doctor.id)
    else:
        # Klucz obcy bez kaskady w bazie - zostaje po koncie, które wcześniej należało do serwisu sprzątającego.
        db.execute(update(RoomCleaning).where(RoomCleaning.cleaned_by_id == doctor.id).values(cleaned_by_id=None))
        db.delete(doctor)
    db.commit()
