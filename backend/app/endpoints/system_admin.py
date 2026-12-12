from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from app.core import system_admin
from app.database import get_db
from app.endpoints.deps import get_current_system_admin
from app.schemas import SystemOverviewOut, SystemUserOut

router = APIRouter(prefix="/api/system", tags=["system"], dependencies=[Depends(get_current_system_admin)])


@router.get("/overview", response_model=SystemOverviewOut)
def get_overview(db: DbSession = Depends(get_db)):
    return system_admin.get_overview(db)


@router.get("/users", response_model=list[SystemUserOut])
def list_users(db: DbSession = Depends(get_db)):
    return system_admin.list_users(db)
