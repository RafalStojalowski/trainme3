from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from app.core.errors import ConflictError
from app.core.usage import ensure_client_usage
from app.core.voice.telephony import sync_phone_numbers
from app.models import Assistant, User
from app.schemas import AssistantUpdate

# Asystent jest jeden na konto: liczba asystentów z konfiguratora przekłada się tylko na pulę minut.
ASSISTANT_NAME = "Wirtualny asystent"
# Jedyny dostępny głos (identyfikator w Fish Audio: settings.assistant_voice_id).
ASSISTANT_VOICE = "Wojciech"


def account_assistant(db: DbSession, user: User) -> Assistant:
    """Asystent konta - tworzony przy pierwszym użyciu, jeśli jeszcze go nie ma."""
    ensure_client_usage(db, user)
    assistant = db.scalar(select(Assistant).where(Assistant.user_id == user.id).order_by(Assistant.id).limit(1))
    if assistant:
        return assistant
    assistant = Assistant(user_id=user.id, name=ASSISTANT_NAME, status="offline", voice=ASSISTANT_VOICE, traits="")
    db.add(assistant)
    db.commit()
    db.refresh(assistant)
    return assistant


def list_assistants(db: DbSession, user: User):
    # Zostaje dla stron, które grupują rozmowy po asystencie - zawsze jeden element.
    return [account_assistant(db, user)]


def _ensure_phone_number_free(db: DbSession, phone_number: str, assistant_id: int | None = None) -> None:
    # Numer identyfikuje asystenta przy połączeniu przychodzącym, więc musi być unikalny w całym systemie.
    taken = db.scalar(
        select(Assistant.id).where(Assistant.phone_number == phone_number, Assistant.id != assistant_id)
    )
    if taken:
        raise ConflictError("Ten numer telefonu jest już przypisany do innego konta.")


def update_assistant(db: DbSession, user: User, payload: AssistantUpdate):
    assistant = account_assistant(db, user)
    previous_phone_number = assistant.phone_number

    data = payload.model_dump(exclude_unset=True)
    if data.get("phone_number"):
        _ensure_phone_number_free(db, data["phone_number"], assistant.id)
    for field, value in data.items():
        setattr(assistant, field, value)

    db.commit()
    db.refresh(assistant)

    if assistant.phone_number != previous_phone_number:
        sync_phone_numbers(db)
    return assistant
