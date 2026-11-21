import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session as DbSession

from app.config import settings
from app.database import get_db
from app.models import DemoAccount, DemoSession, User
from app.models import Session as SessionModel
from app.roles import ADMINISTRATOR, CLEANING_ROLES, CLIENT, MANAGER_ROLES, SYSTEM_ADMIN, is_reserved_email
from app.schemas import DemoAccountOut, PasswordChange, ProfileUpdate, UserCreate, UserLogin, UserOut
from app.request_guard import CSRF_HEADER
from app.security import (
    csrf_token_for,
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _session_expiry() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        minutes=settings.session_ttl_minutes
    )


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
        domain=settings.session_cookie_domain,
        max_age=settings.session_ttl_minutes * 60,
        path="/",
    )


def _create_session(db: DbSession, user: User, request: Request) -> str:
    token = generate_session_token()
    db_session = SessionModel(
        token_hash=hash_session_token(token),
        user_id=user.id,
        expires_at=_session_expiry(),
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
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


def get_current_demo_account(
    request: Request,
    response: Response,
    db: DbSession = Depends(get_db),
) -> DemoAccount:
    """Zalogowane konto pokazowe. Sesje demo żyją w osobnej tabeli - zwykłe API ich nie rozpoznaje i odwrotnie."""
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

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
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    db_session.expires_at = _demo_session_expiry(db_session.account)
    db.commit()
    _set_session_cookie(response, token)
    response.headers[CSRF_HEADER] = csrf_token_for(token)
    return db_session.account


def _login_demo(db: DbSession, email: str, password: str, request: Request, response: Response) -> DemoAccountOut | None:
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
    _set_session_cookie(response, token)
    response.headers[CSRF_HEADER] = csrf_token_for(token)
    return demo_account_out(account)


def get_current_user(
    request: Request,
    response: Response,
    db: DbSession = Depends(get_db),
) -> User:
    token = request.cookies.get(settings.session_cookie_name)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")

    token_hash = hash_session_token(token)
    db_session = db.scalar(select(SessionModel).where(SessionModel.token_hash == token_hash))

    now = datetime.datetime.now(datetime.timezone.utc)
    expires_at = db_session.expires_at.replace(tzinfo=datetime.timezone.utc) if db_session else None

    if not db_session or expires_at < now:
        if db_session:
            db.delete(db_session)
            db.commit()
        response.delete_cookie(settings.session_cookie_name, path="/")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")

    # Sliding expiration - każde użycie przedłuża sesję i odświeża ciasteczko.
    db_session.expires_at = _session_expiry()
    db.commit()
    _set_session_cookie(response, token)
    response.headers[CSRF_HEADER] = csrf_token_for(token)

    return db_session.user


def require_roles(*roles: str):
    """Zależność FastAPI: wpuszcza tylko zalogowanych użytkowników o jednej z podanych ról."""

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return current_user

    return dependency


get_current_manager = require_roles(*MANAGER_ROLES)
get_current_admin = require_roles(ADMINISTRATOR)
get_current_cleaning_user = require_roles(*CLEANING_ROLES)
get_current_system_admin = require_roles(SYSTEM_ADMIN)


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, db: DbSession = Depends(get_db)):
    existing = (
        is_reserved_email(payload.email)
        or db.scalar(select(User).where(User.email == payload.email))
        or db.scalar(select(DemoAccount).where(DemoAccount.email == payload.email))
    )
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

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


@router.post("/login", response_model=UserOut | DemoAccountOut)
def login(payload: UserLogin, request: Request, response: Response, db: DbSession = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email))

    # Konta pokazowe logują się tym samym formularzem, ale ich sesja trafia do osobnej tabeli demo_sessions.
    if not user:
        demo = _login_demo(db, payload.email, payload.password, request, response)
        if demo:
            return demo

    # Ta sama wiadomość dla złego maila i złego hasła - nie zdradzamy, które pole było błędne.
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    token = _create_session(db, user, request)
    _set_session_cookie(response, token)
    response.headers[CSRF_HEADER] = csrf_token_for(token)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: DbSession = Depends(get_db)):
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        token_hash = hash_session_token(token)
        db_session = db.scalar(select(SessionModel).where(SessionModel.token_hash == token_hash))
        if db_session:
            db.delete(db_session)
        # Ten sam endpoint wylogowuje konto pokazowe.
        demo_session = db.scalar(select(DemoSession).where(DemoSession.token_hash == token_hash))
        if demo_session:
            db.delete(demo_session)
        db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")


@router.get("/me", response_model=UserOut)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.patch("/me", response_model=UserOut)
def update_profile(
    payload: ProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    full_name = payload.full_name.strip()
    if not full_name:
        raise HTTPException(status_code=422, detail="Name cannot be empty")
    current_user.full_name = full_name
    db.commit()
    db.refresh(current_user)
    return current_user


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: PasswordChange,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid current password")

    current_user.hashed_password = hash_password(payload.new_password)

    # Po zmianie hasła wylogowujemy pozostałe urządzenia - zostaje tylko bieżąca sesja.
    token = request.cookies.get(settings.session_cookie_name)
    keep_hash = hash_session_token(token) if token else None
    db.execute(
        delete(SessionModel).where(
            SessionModel.user_id == current_user.id,
            SessionModel.token_hash != keep_hash,
        )
    )
    db.commit()
