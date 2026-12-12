from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session as DbSession

from app.core import demo_voice
from app.database import get_db
from app.endpoints.deps import get_current_demo_account
from app.models import DemoAccount
from app.schemas import DemoCallOut, DemoCallStatsOut, DemoTestChatIn, DemoTestChatOut, DemoTestInfoOut, TestSpeechIn

router = APIRouter(prefix="/api/demo", tags=["demo-voice"])


@router.get("/test/info", response_model=DemoTestInfoOut)
def test_info(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    return demo_voice.test_info(db, account)


@router.post("/test/chat", response_model=DemoTestChatOut)
def test_chat(
    payload: DemoTestChatIn,
    account: DemoAccount = Depends(get_current_demo_account),
    db: DbSession = Depends(get_db),
):
    return demo_voice.test_chat(db, account, payload)


@router.post("/test/speech")
def test_speech(payload: TestSpeechIn, account: DemoAccount = Depends(get_current_demo_account)):
    return Response(content=demo_voice.test_speech(payload), media_type="audio/mpeg")


@router.get("/calls", response_model=list[DemoCallOut])
def list_calls(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    return demo_voice.list_calls(db, account)


@router.get("/calls/stats", response_model=DemoCallStatsOut)
def call_stats(account: DemoAccount = Depends(get_current_demo_account), db: DbSession = Depends(get_db)):
    return demo_voice.call_stats(db, account)
