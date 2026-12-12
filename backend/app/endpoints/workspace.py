from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from app.core import workspace
from app.database import get_db
from app.endpoints.deps import get_current_manager, get_current_user
from app.models import User
from app.schemas import WorkspaceOut, WorkspaceUpdate

# Konfigurator systemu: klient wybiera moduły (klocki) i ich ustawienia.
router = APIRouter(prefix="/api/workspace", tags=["workspace"])


@router.get("", response_model=WorkspaceOut)
def get_workspace(current_user: User = Depends(get_current_user), db: DbSession = Depends(get_db)):
    return workspace.get_workspace(db, current_user)


@router.put("", response_model=WorkspaceOut)
def update_workspace(
    payload: WorkspaceUpdate,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return workspace.update_workspace(db, current_user, payload)
