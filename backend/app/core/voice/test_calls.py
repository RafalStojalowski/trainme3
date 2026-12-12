"""Stan integracji głosowych i rozmowa próbna z przeglądarki (przez LiveKit, bez telefonii)."""

import datetime
import json
import uuid

from livekit import api
from sqlalchemy.orm import Session as DbSession

from app.config import settings
from app.core.assistants import account_assistant
from app.core.errors import ServiceUnavailableError
from app.models import User
from app.schemas import IntegrationStatusOut, TestCallOut


def integration_status() -> IntegrationStatusOut:
    return IntegrationStatusOut(
        livekit=settings.livekit_configured,
        gemini=bool(settings.google_api_key),
        fish_audio=bool(settings.fish_audio_api_key),
        soniox=bool(settings.soniox_api_key),
    )


def start_test_call(db: DbSession, user: User) -> TestCallOut:
    """Rozmowa próbna z przeglądarki - omija telefonię, reszta potoku jest identyczna jak przy telefonie."""
    if not settings.livekit_configured:
        raise ServiceUnavailableError("LiveKit nie jest skonfigurowany - uzupełnij klucze w backend/.env.")
    assistant_id = account_assistant(db, user).id

    room_name = f"test-{assistant_id}-{uuid.uuid4().hex[:8]}"
    # Worker rozpoznaje asystenta po metadanych zadania zamiast po numerze telefonu.
    token = (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(f"tester-{user.id}")
        .with_ttl(datetime.timedelta(hours=1))
        .with_grants(api.VideoGrants(room_join=True, room=room_name))
        .with_room_config(
            api.RoomConfiguration(
                agents=[
                    api.RoomAgentDispatch(
                        agent_name=settings.livekit_agent_name,
                        metadata=json.dumps({"assistant_id": assistant_id}),
                    )
                ]
            )
        )
        .to_jwt()
    )
    return TestCallOut(url=settings.livekit_url, token=token)
