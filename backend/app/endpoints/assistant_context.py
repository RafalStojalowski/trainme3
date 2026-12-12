from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from app.core import assistant_context
from app.core.modules import KNOWLEDGE
from app.database import get_db
from app.endpoints.deps import get_current_manager, require_module
from app.models import User
from app.schemas import ContextDocument, ContextOut

# Kontekst wspólny dla wszystkich asystentów konta: wiedza o obiektach, z której korzystają w rozmowie.
router = APIRouter(
    prefix="/api/assistant-context", tags=["assistant-context"], dependencies=[Depends(require_module(KNOWLEDGE))]
)


@router.get("", response_model=ContextOut)
def get_assistant_context(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return assistant_context.get_assistant_context(db, current_user)


@router.put("", response_model=ContextOut)
def update_assistant_context(
    payload: ContextDocument,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return assistant_context.update_assistant_context(db, current_user, payload)
