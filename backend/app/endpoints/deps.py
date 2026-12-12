"""Zależności FastAPI wspólne dla endpointów: ciasteczko sesji, zalogowany użytkownik, rola i moduł konta."""

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session as DbSession

from app.config import settings
from app.core import auth, doctors
from app.core.modules import ensure_module
from app.core.roles import ADMINISTRATOR, CLEANING_ROLES, MANAGER_ROLES, SYSTEM_ADMIN
from app.core.security import csrf_token_for
from app.database import get_db
from app.models import DemoAccount, User
from app.request_guard import CSRF_HEADER


def session_token(request: Request) -> str | None:
    return request.cookies.get(settings.session_cookie_name)


def send_session(response: Response, token: str) -> None:
    """Ustawia (albo odświeża) ciasteczko sesji i odsyła wyprowadzony z niego token CSRF."""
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
    response.headers[CSRF_HEADER] = csrf_token_for(token)


def get_current_user(request: Request, response: Response, db: DbSession = Depends(get_db)) -> User:
    token = session_token(request)
    user = auth.authenticate_user(db, token)
    send_session(response, token)
    return user


def get_current_demo_account(request: Request, response: Response, db: DbSession = Depends(get_db)) -> DemoAccount:
    """Zalogowane konto pokazowe. Sesje demo żyją w osobnej tabeli - zwykłe API ich nie rozpoznaje i odwrotnie."""
    token = session_token(request)
    account = auth.authenticate_demo_account(db, token)
    send_session(response, token)
    return account


def require_roles(*roles: str):
    """Wpuszcza tylko zalogowanych użytkowników o jednej z podanych ról."""

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        auth.ensure_role(current_user, roles)
        return current_user

    return dependency


get_current_manager = require_roles(*MANAGER_ROLES)
get_current_admin = require_roles(ADMINISTRATOR)
get_current_cleaning_user = require_roles(*CLEANING_ROLES)
get_current_system_admin = require_roles(SYSTEM_ADMIN)


def get_current_viewer(current_user: User = Depends(get_current_user), db: DbSession = Depends(get_db)) -> User:
    """Tylko do odczytów (GET): zwraca konto, którego dane wolno oglądać. Dla lekarza to konto właściciela
    gabinetu, więc nie wolno użyć tej zależności w endpoincie, który cokolwiek zapisuje."""
    return doctors.data_owner_for(db, current_user)


def require_module(key: str):
    """Endpoint działa tylko wtedy, gdy moduł (app/core/modules.py) jest włączony w systemie konta."""

    def dependency(current_user: User = Depends(get_current_user), db: DbSession = Depends(get_db)) -> User:
        ensure_module(db, current_user, key)
        return current_user

    return dependency
