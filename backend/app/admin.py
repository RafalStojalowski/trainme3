from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import aliased

from app.auth import get_current_admin
from app.config import settings
from app.database import get_db
from app.models import Booking, Location, Resource, RoomCleaning, User, cleaner_locations
from app.models import Session as SessionModel
from app.roles import ADMINISTRATOR, MANAGER_ROLES, ROOM_CLEANER, SYSTEM_ADMIN, is_reserved_email
from app.schemas import AdminStatsOut, AdminUserCreate, AdminUserOut, AdminUserUpdate, PathId
from app.security import hash_password

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(get_current_admin)])


def promote_configured_admins(db: DbSession) -> None:
    """Nadaje rolę administratora kontom wymienionym w ADMIN_EMAILS (wywoływane przy starcie)."""
    emails = settings.admin_email_list
    if not emails:
        return
    db.execute(
        update(User)
        # Administratora systemu nie degradujemy - jego rola stoi ponad ADMIN_EMAILS.
        .where(func.lower(User.email).in_(emails), User.role.not_in((ADMINISTRATOR, SYSTEM_ADMIN)))
        .values(role=ADMINISTRATOR, employer_id=None)
    )
    db.commit()


def _user_rows(db: DbSession, user_id: int | None = None) -> list[AdminUserOut]:
    employer = aliased(User)
    location_count = (
        select(func.count(Location.id)).where(Location.user_id == User.id).correlate(User).scalar_subquery()
    )
    query = (
        select(User, employer.full_name, employer.email, location_count)
        .outerjoin(employer, User.employer_id == employer.id)
        # Administratorzy systemu są poza zasięgiem panelu administratora.
        .where(User.role != SYSTEM_ADMIN)
        .order_by(User.id)
    )
    if user_id is not None:
        query = query.where(User.id == user_id)

    return [
        AdminUserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            employer_id=user.employer_id,
            employer_name=(employer_name or employer_email) if user.employer_id else None,
            location_count=locations,
            created_at=user.created_at,
        )
        for user, employer_name, employer_email, locations in db.execute(query).all()
    ]


def _resolve_employer_id(db: DbSession, role: str, employer_id: int | None, user_id: int | None) -> int | None:
    """Pracodawcę ma tylko room_cleaner; musi to być istniejący klient lub administrator."""
    if role != ROOM_CLEANER or employer_id is None:
        return None
    employer = db.get(User, employer_id)
    if not employer or employer.id == user_id or employer.role not in MANAGER_ROLES:
        raise HTTPException(status_code=422, detail="Invalid employer")
    return employer.id


@router.get("/users", response_model=list[AdminUserOut])
def list_users(db: DbSession = Depends(get_db)):
    return _user_rows(db)


@router.get("/stats", response_model=AdminStatsOut)
def get_stats(db: DbSession = Depends(get_db)):
    return AdminStatsOut(
        users=db.scalar(select(func.count(User.id))),
        locations=db.scalar(select(func.count(Location.id))),
        resources=db.scalar(select(func.count(Resource.id))),
        bookings=db.scalar(select(func.count(Booking.id))),
    )


@router.post("/users", response_model=AdminUserOut, status_code=status.HTTP_201_CREATED)
def create_user(payload: AdminUserCreate, db: DbSession = Depends(get_db)):
    if is_reserved_email(payload.email) or db.scalar(select(User).where(User.email == payload.email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    full_name = payload.full_name.strip()
    if not full_name:
        raise HTTPException(status_code=422, detail="Name cannot be empty")

    user = User(
        email=payload.email,
        full_name=full_name,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        employer_id=_resolve_employer_id(db, payload.role, payload.employer_id, None),
    )
    db.add(user)
    db.commit()
    return _user_rows(db, user.id)[0]


@router.patch("/users/{user_id}", response_model=AdminUserOut)
def update_user(
    user_id: PathId,
    payload: AdminUserUpdate,
    current_admin: User = Depends(get_current_admin),
    db: DbSession = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user or user.role == SYSTEM_ADMIN:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    full_name = payload.full_name.strip()
    if not full_name:
        raise HTTPException(status_code=422, detail="Name cannot be empty")

    # Administrator nie może odebrać roli sam sobie - dzięki temu zawsze zostaje choć jeden.
    if user.id == current_admin.id and payload.role != ADMINISTRATOR:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot change your own role")

    employer_id = _resolve_employer_id(db, payload.role, payload.employer_id, user.id)

    # Konto, które przestaje zarządzać obiektami, nie może dalej być niczyim pracodawcą.
    if payload.role not in MANAGER_ROLES:
        db.execute(update(User).where(User.employer_id == user.id).values(employer_id=None))

    # Wybór budynków należy do pracodawcy - po zmianie roli lub pracodawcy wraca domyślne "wszystkie".
    if payload.role != user.role or employer_id != user.employer_id:
        db.execute(delete(cleaner_locations).where(cleaner_locations.c.cleaner_id == user.id))
        user.cleans_all_locations = True

    user.full_name = full_name
    user.role = payload.role
    user.employer_id = employer_id

    if payload.password:
        user.hashed_password = hash_password(payload.password)
        # Reset hasła przez administratora wylogowuje to konto ze wszystkich urządzeń.
        db.execute(delete(SessionModel).where(SessionModel.user_id == user.id))

    db.commit()
    return _user_rows(db, user.id)[0]


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: PathId,
    current_admin: User = Depends(get_current_admin),
    db: DbSession = Depends(get_db),
):
    if user_id == current_admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete your own account")

    user = db.get(User, user_id)
    if not user or user.role == SYSTEM_ADMIN:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    # Powiązania bez kaskady w bazie: sprzątający tracą pracodawcę, a wpisy w dzienniku autora.
    db.execute(update(User).where(User.employer_id == user.id).values(employer_id=None))
    db.execute(update(RoomCleaning).where(RoomCleaning.cleaned_by_id == user.id).values(cleaned_by_id=None))
    db.delete(user)
    db.commit()
