from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from app.auth import get_current_manager
from app.database import get_db
from app.models import Location, User
from app.modules import KNOWLEDGE, mode_resources, require_module, visible_location_conditions, workspace_for
from app.schemas import CONTEXT_MAX_CHARS, ContextDocument, ContextLocationOut, ContextOut, ContextResourceOut, LocationOut
from app.voice.context import DEFAULT_CONTEXT, load_context

# Kontekst wspólny dla wszystkich asystentów konta: wiedza o obiektach, z której korzystają w rozmowie.
router = APIRouter(
    prefix="/api/assistant-context", tags=["assistant-context"], dependencies=[Depends(require_module(KNOWLEDGE))]
)


def _context_out(db: DbSession, user: User) -> ContextOut:
    document = load_context(user)
    locations = db.scalars(
        select(Location)
        .where(*visible_location_conditions(db, user))
        .options(selectinload(Location.resources))
        .order_by(Location.id)
    ).all()
    workspace = workspace_for(db, user)
    return ContextOut(
        sections=document.sections,
        is_default=document == DEFAULT_CONTEXT,
        max_chars=CONTEXT_MAX_CHARS,
        # Tylko zasoby aktualnego trybu (pokoje albo „cały lokal”) - tak, jak widzi je asystent.
        locations=[
            ContextLocationOut(
                **LocationOut.model_validate(location).model_dump(),
                resources=[
                    ContextResourceOut.model_validate(resource)
                    for resource in mode_resources(location.resources, workspace)
                ],
            )
            for location in locations
        ],
    )


@router.get("", response_model=ContextOut)
def get_assistant_context(current_user: User = Depends(get_current_manager), db: DbSession = Depends(get_db)):
    return _context_out(db, current_user)


@router.put("", response_model=ContextOut)
def update_assistant_context(
    payload: ContextDocument,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    # Dokument domyślny przechowujemy jako NULL - dzięki temu przyszłe zmiany domyślnego układu obejmą to konto.
    current_user.assistant_context = None if payload == DEFAULT_CONTEXT else payload.model_dump_json()
    db.commit()
    db.refresh(current_user)
    return _context_out(db, current_user)
