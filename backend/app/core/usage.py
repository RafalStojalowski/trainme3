from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.models import ClientUsage, User


def ensure_client_usage(db: DbSession, user: User) -> None:
    """Licznik minut konta - pusty, dopóki konfigurator nie ustali puli (PUT /api/workspace)."""
    if db.scalar(select(ClientUsage).where(ClientUsage.user_id == user.id)):
        return
    db.add(ClientUsage(user_id=user.id, minutes_used=0, minutes_included=0))
    db.commit()


def get_usage(db: DbSession, user: User):
    ensure_client_usage(db, user)

    usage = db.scalar(select(ClientUsage).where(ClientUsage.user_id == user.id))
    return usage
