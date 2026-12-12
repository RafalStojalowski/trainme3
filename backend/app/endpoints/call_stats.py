from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session as DbSession

from app.core import call_stats
from app.database import get_db
from app.endpoints.deps import get_current_manager
from app.models import User
from app.schemas import MAX_DB_ID, CallStatsOut

# Statystyki rozmów asystentów: wyniki, godziny szczytu, najczęstsze pytania i powody niepowodzeń.
router = APIRouter(prefix="/api/calls", tags=["calls"])


@router.get("/stats", response_model=CallStatsOut)
def get_call_stats(
    days: int = Query(30, ge=0, le=365, description="Okres w dniach; 0 = cały czas"),
    assistant_id: int | None = Query(None, ge=1, le=MAX_DB_ID),
    # Wynik Date.getTimezoneOffset() z przeglądarki (minuty); pozwala pokazać godziny szczytu w jej czasie.
    tz_offset: int = Query(0, ge=-840, le=840),
    current_user: User = Depends(get_current_manager),
    db: DbSession = Depends(get_db),
):
    return call_stats.get_call_stats(db, current_user, days, assistant_id, tz_offset)
