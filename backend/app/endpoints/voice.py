from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session as DbSession

from app.core.assistants import account_assistant
from app.core.voice import test_calls, testing
from app.database import get_db
from app.endpoints.deps import get_current_manager
from app.models import User
from app.schemas import IntegrationStatusOut, TestCallOut, TestChatIn, TestChatOut, TestInfoOut, TestSpeechIn

router = APIRouter(prefix="/api", tags=["voice"])


@router.get("/integrations", response_model=IntegrationStatusOut)
def get_integrations(current_user: User = Depends(get_current_manager)):
    return test_calls.integration_status()


@router.post("/assistant/test-call", response_model=TestCallOut)
def start_test_call(
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return test_calls.start_test_call(db, current_user)


@router.get("/assistant/test/info", response_model=TestInfoOut)
def get_test_info(
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return testing.test_info(db, account_assistant(db, current_user))


@router.post("/assistant/test/chat", response_model=TestChatOut)
def test_chat(
    payload: TestChatIn,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    assistant = account_assistant(db, current_user)
    history = [(message.role, message.text) for message in payload.messages]
    return testing.run_chat(db, assistant, history)


@router.post("/assistant/test/speech")
def test_speech(
    payload: TestSpeechIn,
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    assistant = account_assistant(db, current_user)
    audio = testing.synthesize_speech(assistant, payload.text)
    return Response(content=audio, media_type="audio/mpeg")
