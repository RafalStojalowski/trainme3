from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession
from sqlalchemy.orm import selectinload

from app.core.modules import mode_resources, visible_location_conditions, workspace_for
from app.core.voice.context import DEFAULT_CONTEXT, load_context
from app.models import Location, User
from app.schemas import (
    CONTEXT_MAX_CHARS,
    ContextDocument,
    ContextLocationOut,
    ContextOut,
    ContextResourceOut,
    LocationOut,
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


def get_assistant_context(db: DbSession, user: User):
    return _context_out(db, user)


def update_assistant_context(db: DbSession, user: User, payload: ContextDocument):
    # Dokument domyślny przechowujemy jako NULL - dzięki temu przyszłe zmiany domyślnego układu obejmą to konto.
    user.assistant_context = None if payload == DEFAULT_CONTEXT else payload.model_dump_json()
    db.commit()
    db.refresh(user)
    return _context_out(db, user)
