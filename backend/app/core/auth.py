"""Konta i sesje: rejestracja, logowanie, odczyt sesji po tokenie, profil i hasło.

Token z ciasteczka przekazuje i odbiera warstwa HTTP (app/endpoints/deps.py) - w bazie jest tylko jego skrót.
"""

import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app.config import settings
from app.core.errors import BadRequestError, ConflictError, ForbiddenError, InvalidInputError, NotAuthenticatedError
from app.core.roles import ADMINISTRATOR, CLIENT, is_reserved_email
from app.core.security import generate_session_token, hash_password, hash_session_token, verify_password
from app.models import DemoAccount, DemoSession, User
from app.models import Session as SessionModel
from app.schemas import DemoAccountOut, PasswordChange, ProfileUpdate, UserCreate, UserLogin


def _session_expiry() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        minutes=settings.session_ttl_minutes
    )


def _create_session(db: DbSession, user: User, user_agent: str | None, ip_address: str | None) -> str:
    token = generate_session_token()
    db_session = SessionModel(
        token_hash=hash_session_token(token),
        user_id=user.id,
        expires_at=_session_expiry(),
        user_agent=user_agent,
        ip_address=ip_address,
    )
    db.add(db_session)
    db.commit()
    return token


def _utc(value: datetime.datetime) -> datetime.datetime:
    return value.replace(tzinfo=datetime.timezone.utc) if value.tzinfo is None else value


def demo_account_out(account: DemoAccount) -> DemoAccountOut:
    return DemoAccountOut(
        id=account.id,
        email=account.email,
        full_name=account.label or "Konto pokazowe",
        expires_at=_utc(account.expires_at),
        configured=account.configured_at is not None,
    )


def _demo_session_expiry(account: DemoAccount) -> datetime.datetime:
    # Sesja konta pokazowego nie może przeżyć samego konta.
    return min(_session_expiry(), _utc(account.expires_at))


def authenticate_demo_account(db: DbSession, token: str | None) -> DemoAccount:
    """Konto pokazowe z aktywnej sesji demo; przedłuża sesję."""
    if not token:
        raise NotAuthenticatedError("Not authenticated")

    db_session = db.scalar(select(DemoSession).where(DemoSession.token_hash == hash_session_token(token)))
    now = datetime.datetime.now(datetime.timezone.utc)
    if (
        not db_session
        or _utc(db_session.expires_at) < now
        or _utc(db_session.account.expires_at) < now
    ):
        if db_session:
            db.delete(db_session)
            db.commit()
        raise NotAuthenticatedError("Session expired")

    db_session.expires_at = _demo_session_expiry(db_session.account)
    db.commit()
    return db_session.account


def authenticate_user(db: DbSession, token: str | None) -> User:
    """Użytkownik z aktywnej sesji; każde użycie przedłuża sesję (sliding expiration)."""
    if not token:
        raise NotAuthenticatedError("Not authenticated")

    db_session = db.scalar(select(SessionModel).where(SessionModel.token_hash == hash_session_token(token)))
    if not db_session or _utc(db_session.expires_at) < datetime.datetime.now(datetime.timezone.utc):
        if db_session:
            db.delete(db_session)
            db.commit()
        raise NotAuthenticatedError("Session expired")

    db_session.expires_at = _session_expiry()
    db.commit()
    return db_session.user


def ensure_role(user: User, roles: tuple[str, ...]) -> None:
    if user.role not in roles:
        raise ForbiddenError("Insufficient permissions")


def email_taken(db: DbSession, email: str) -> bool:
    return bool(
        is_reserved_email(email)
        or db.scalar(select(User.id).where(User.email == email))
        or db.scalar(select(DemoAccount.id).where(DemoAccount.email == email))
    )


def end_sessions(db: DbSession, user_id: int) -> None:
    """Wylogowuje konto ze wszystkich urządzeń (zatwierdza wywołujący)."""
    db.execute(delete(SessionModel).where(SessionModel.user_id == user_id))


def register(db: DbSession, payload: UserCreate) -> User:
    if email_taken(db, payload.email):
        raise ConflictError("Email already registered")

    user = User(
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        # Samodzielna rejestracja tworzy klienta; inne role nadaje administrator w panelu.
        role=ADMINISTRATOR if payload.email.lower() in settings.admin_email_list else CLIENT,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _login_demo(db: DbSession, email: str, password: str) -> tuple[DemoAccountOut, str] | None:
    account = db.scalar(select(DemoAccount).where(DemoAccount.email == email))
    if not account or not verify_password(password, account.hashed_password):
        return None
    # Wygasłe konto pokazowe zachowuje się jak nieistniejące - bez zdradzania, że kiedyś istniało.
    if _utc(account.expires_at) < datetime.datetime.now(datetime.timezone.utc):
        return None
    token = generate_session_token()
    db.add(
        DemoSession(
            token_hash=hash_session_token(token),
            account_id=account.id,
            expires_at=_demo_session_expiry(account),
        )
    )
    db.commit()
    return demo_account_out(account), token


def login(
    db: DbSession, payload: UserLogin, user_agent: str | None, ip_address: str | None
) -> tuple[User | DemoAccountOut, str]:
    """Zwraca zalogowane konto i token nowej sesji."""
    user = db.scalar(select(User).where(User.email == payload.email))

    # Konta pokazowe logują się tym samym formularzem, ale ich sesja trafia do osobnej tabeli demo_sessions.
    if not user:
        demo = _login_demo(db, payload.email, payload.password)
        if demo:
            return demo

    # Ta sama wiadomość dla złego maila i złego hasła - nie zdradzamy, które pole było błędne.
    if not user or not verify_password(payload.password, user.hashed_password):
        raise NotAuthenticatedError("Invalid email or password")

    return user, _create_session(db, user, user_agent, ip_address)


def logout(db: DbSession, token: str | None) -> None:
    if not token:
        return
    token_hash = hash_session_token(token)
    db_session = db.scalar(select(SessionModel).where(SessionModel.token_hash == token_hash))
    if db_session:
        db.delete(db_session)
    # To samo wylogowanie obsługuje konto pokazowe.
    demo_session = db.scalar(select(DemoSession).where(DemoSession.token_hash == token_hash))
    if demo_session:
        db.delete(demo_session)
    db.commit()


def update_profile(db: DbSession, user: User, payload: ProfileUpdate) -> User:
    full_name = payload.full_name.strip()
    if not full_name:
        raise InvalidInputError("Name cannot be empty")
    user.full_name = full_name
    db.commit()
    db.refresh(user)
    return user


def change_password(db: DbSession, user: User, payload: PasswordChange, current_token: str | None) -> None:
    if not verify_password(payload.current_password, user.hashed_password):
        raise BadRequestError("Invalid current password")

    user.hashed_password = hash_password(payload.new_password)

    # Po zmianie hasła wylogowujemy pozostałe urządzenia - zostaje tylko bieżąca sesja.
    keep_hash = hash_session_token(current_token) if current_token else None
    db.execute(
        delete(SessionModel).where(
            SessionModel.user_id == user.id,
            SessionModel.token_hash != keep_hash,
        )
    )
    db.commit()
