from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin import promote_configured_admins
from app.admin import router as admin_router
from app.assistant_context import router as assistant_context_router
from app.assistants import router as assistants_router
from app.auth import router as auth_router
from app.business import router as business_router
from app.offerings import router as offerings_router
from app.call_settings import router as call_settings_router
from app.call_stats import router as call_stats_router
from app.calls import router as calls_router
from app.cleaners import router as cleaners_router
from app.cleaning import router as cleaning_router
from app.config import settings
from app.database import SessionLocal, get_db
from app.demo import admin_router as demo_admin_router
from app.demo import purge_expired_demo_accounts
from app.demo import router as demo_router
from app.demo_voice import router as demo_voice_router
from app.system_admin import router as system_router
from app.models import Greeting
from app.request_guard import CSRF_HEADER, guard_requests
from app.schemas import GreetingOut
from app.seed import seed_demo_data
from app.voice.router import router as voice_router
from app.workspace import router as workspace_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    with SessionLocal() as db:
        seed_demo_data(db)
        promote_configured_admins(db)
        purge_expired_demo_accounts(db)
    yield


app = FastAPI(title="Train.me API", lifespan=lifespan)

# Kolejność ma znaczenie: middleware dodany później jest bardziej zewnętrzny. CORS musi owijać
# strażnika, żeby jego odpowiedzi 403 też dostały nagłówki CORS i frontend mógł je odczytać.
app.middleware("http")(guard_requests)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,  # wymagane, by przeglądarka wysyłała ciasteczko sesji do innego originu (Vite dev server)
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", CSRF_HEADER],
    expose_headers=[CSRF_HEADER],  # frontend odczytuje stąd token (patrz frontend/src/lib/api.js)
)

app.include_router(auth_router)
app.include_router(assistants_router)
app.include_router(voice_router)
app.include_router(call_stats_router)
app.include_router(call_settings_router)
app.include_router(assistant_context_router)
app.include_router(calls_router)
app.include_router(admin_router)
app.include_router(cleaning_router)
app.include_router(cleaners_router)
app.include_router(workspace_router)
app.include_router(business_router)
app.include_router(offerings_router)
app.include_router(demo_router)
app.include_router(demo_voice_router)
app.include_router(demo_admin_router)
app.include_router(system_router)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/api/greeting", response_model=GreetingOut)
def get_greeting(db: Session = Depends(get_db)):
    greeting = db.scalar(select(Greeting).limit(1))
    return greeting
