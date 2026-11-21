import datetime
import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from livekit import api
from sqlalchemy.orm import Session as DbSession

from app.assistants import account_assistant
from app.auth import get_current_manager
from app.config import settings
from app.database import get_db
from app.models import User
from app.schemas import (
    IntegrationStatusOut,
    TestCallOut,
    TestChatIn,
    TestChatOut,
    TestInfoOut,
    TestSpeechIn,
)
from app.voice.prompt import build_instructions, call_intro_for, opening_line
from app.voice.testing import TestServiceError, run_chat, synthesize_speech

router = APIRouter(prefix="/api", tags=["voice"])

@router.get("/integrations", response_model=IntegrationStatusOut)
def get_integrations(current_user: User = Depends(get_current_manager)):
    return IntegrationStatusOut(
        livekit=settings.livekit_configured,
        gemini=bool(settings.google_api_key),
        fish_audio=bool(settings.fish_audio_api_key),
        soniox=bool(settings.soniox_api_key),
    )


@router.post("/assistant/test-call", response_model=TestCallOut)
def start_test_call(
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    """Rozmowa próbna z przeglądarki - omija telefonię, reszta potoku jest identyczna jak przy telefonie."""
    if not settings.livekit_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LiveKit nie jest skonfigurowany - uzupełnij klucze w backend/.env.",
        )
    assistant_id = account_assistant(db, current_user).id

    room_name = f"test-{assistant_id}-{uuid.uuid4().hex[:8]}"
    # Worker rozpoznaje asystenta po metadanych zadania zamiast po numerze telefonu.
    token = (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(f"tester-{current_user.id}")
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


def _call_test_service(run):
    try:
        return run()
    except TestServiceError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from None


@router.get("/assistant/test/info", response_model=TestInfoOut)
def get_test_info(
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    assistant = account_assistant(db, current_user)
    return TestInfoOut(
        greeting=opening_line(assistant, call_intro_for(db, assistant)),
        instructions=build_instructions(assistant),
    )


@router.post("/assistant/test/chat", response_model=TestChatOut)
def test_chat(
    payload: TestChatIn,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    assistant = account_assistant(db, current_user)
    history = [(message.role, message.text) for message in payload.messages]
    return _call_test_service(lambda: run_chat(db, assistant, history))


@router.post("/assistant/test/speech")
def test_speech(
    payload: TestSpeechIn,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    assistant = account_assistant(db, current_user)
    audio = _call_test_service(lambda: synthesize_speech(assistant, payload.text))
    return Response(content=audio, media_type="audio/mpeg")
