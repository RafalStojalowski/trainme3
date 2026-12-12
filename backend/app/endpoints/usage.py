from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from app.core import usage
from app.database import get_db
from app.endpoints.deps import get_current_manager
from app.models import User
from app.schemas import UsageOut

router = APIRouter(prefix="/api", tags=["usage"])


@router.get("/usage/me", response_model=UsageOut)
def get_usage(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return usage.get_usage(db, current_user)
