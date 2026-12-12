from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session as DbSession

from app.core import admin
from app.database import get_db
from app.endpoints.deps import get_current_admin
from app.models import User
from app.schemas import AdminStatsOut, AdminUserCreate, AdminUserOut, AdminUserUpdate, PathId

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(get_current_admin)])


@router.get("/users", response_model=list[AdminUserOut])
def list_users(db: DbSession = Depends(get_db)):
    return admin.list_users(db)


@router.get("/stats", response_model=AdminStatsOut)
def get_stats(db: DbSession = Depends(get_db)):
    return admin.get_stats(db)


@router.post("/users", response_model=AdminUserOut, status_code=status.HTTP_201_CREATED)
def create_user(payload: AdminUserCreate, db: DbSession = Depends(get_db)):
    return admin.create_user(db, payload)


@router.patch("/users/{user_id}", response_model=AdminUserOut)
def update_user(
    user_id: PathId,
    payload: AdminUserUpdate,
    current_admin: User = Depends(get_current_admin),
    db: DbSession = Depends(get_db),
):
    return admin.update_user(db, current_admin, user_id, payload)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: PathId,
    current_admin: User = Depends(get_current_admin),
    db: DbSession = Depends(get_db),
):
    admin.delete_user(db, current_admin, user_id)
