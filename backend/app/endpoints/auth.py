from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session as DbSession

from app.config import settings
from app.core import auth
from app.database import get_db
from app.endpoints.deps import get_current_user, send_session, session_token
from app.models import User
from app.schemas import DemoAccountOut, PasswordChange, ProfileUpdate, UserCreate, UserLogin, UserOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, db: DbSession = Depends(get_db)):
    return auth.register(db, payload)


@router.post("/login", response_model=UserOut | DemoAccountOut)
def login(payload: UserLogin, request: Request, response: Response, db: DbSession = Depends(get_db)):
    account, token = auth.login(
        db,
        payload,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    send_session(response, token)
    return account


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: DbSession = Depends(get_db)):
    auth.logout(db, session_token(request))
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
    return auth.update_profile(db, current_user, payload)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    payload: PasswordChange,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: DbSession = Depends(get_db),
):
    auth.change_password(db, current_user, payload, current_token=session_token(request))
