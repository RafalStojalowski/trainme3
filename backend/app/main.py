import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.core.admin import promote_configured_admins
from app.core.call_reports import run_report_worker
from app.core.demo import purge_expired_demo_accounts
from app.core.system_admin import ensure_system_admin
from app.database import SessionLocal
from app.endpoints import (
    admin,
    assistant_context,
    assistants,
    auth,
    bookings,
    business,
    call_reports,
    call_settings,
    call_stats,
    calls,
    cleaners,
    cleaning,
    demo,
    demo_voice,
    doctors,
    locations,
    offerings,
    patient_cards,
    specialists,
    system_admin,
    usage,
    voice,
    workspace,
)
from app.endpoints.errors import register_error_handlers
from app.request_guard import CSRF_HEADER, guard_requests


@asynccontextmanager
async def lifespan(app: FastAPI):
    with SessionLocal() as db:
        ensure_system_admin(db)
        promote_configured_admins(db)
        purge_expired_demo_accounts(db)
    # Podsumowania zakończonych rozmów (strona „Raporty”) powstają w tle, w procesie API.
    report_worker = asyncio.create_task(run_report_worker())
    yield
    report_worker.cancel()
    await asyncio.gather(report_worker, return_exceptions=True)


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

register_error_handlers(app)

app.include_router(auth.router)
app.include_router(assistants.router)
app.include_router(locations.router)
app.include_router(bookings.router)
app.include_router(usage.router)
app.include_router(voice.router)
app.include_router(call_stats.router)
app.include_router(call_settings.router)
app.include_router(assistant_context.router)
app.include_router(calls.router)
app.include_router(call_reports.router)
app.include_router(patient_cards.router)
app.include_router(admin.router)
app.include_router(cleaning.router)
app.include_router(cleaners.router)
app.include_router(workspace.router)
app.include_router(business.router)
app.include_router(offerings.router)
app.include_router(specialists.router)
app.include_router(doctors.router)
app.include_router(demo.router)
app.include_router(demo_voice.router)
app.include_router(demo.admin_router)
app.include_router(system_admin.router)


@app.get("/healthz")
def healthz():
    return {"status": "ok"}
