from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from app.core import assistants
from app.database import get_db
from app.endpoints.deps import get_current_manager, get_current_viewer
from app.models import User
from app.schemas import AssistantOut, AssistantUpdate

router = APIRouter(prefix="/api", tags=["assistants"])


@router.get("/assistants", response_model=list[AssistantOut])
def list_assistants(current_user: User = Depends(get_current_viewer), db: DbSession = Depends(get_db)):
    return assistants.list_assistants(db, current_user)


@router.get("/assistant", response_model=AssistantOut)
def get_assistant(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return assistants.account_assistant(db, current_user)


@router.patch("/assistant", response_model=AssistantOut)
def update_assistant(
    payload: AssistantUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return assistants.update_assistant(db, current_user, payload)
